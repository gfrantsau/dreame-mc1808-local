"""Test harness: minimal Home Assistant stubs + a scripted Xiaomi account simulator.

Nothing here talks to the network. The simulator mimics the Xiaomi account endpoints used by
``cloud_auth.py`` (login, captcha, identity/e-mail verification, STS, encrypted API).
"""
from __future__ import annotations

import base64
import importlib
import json
import pathlib
import sys
import types
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "dreame_mc1808"
PKG = "dreame_mc1808"
SSECURITY = base64.b64encode(b"0123456789abcdef").decode()
PNG = b"\x89PNG\r\n\x1a\n" + b"fakecaptcha"


# --------------------------------------------------------------------------- HA stubs
def _mod(name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    return module


class _Store:
    _data: dict[str, object] = {}

    def __init__(self, hass, version, key):
        self.key = key

    async def async_load(self):
        value = _Store._data.get(self.key)
        return json.loads(json.dumps(value)) if value is not None else None

    async def async_save(self, data):
        _Store._data[self.key] = json.loads(json.dumps(data))


class _AbortFlow(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class _FlowHandler:
    def __init_subclass__(cls, domain=None, **kwargs):
        super().__init_subclass__(**kwargs)

    context: dict = {}

    @classmethod
    def _noop(cls):
        return None

    def async_remove(self):
        self.removed = True

    def async_show_form(self, *, step_id, data_schema=None, errors=None, description_placeholders=None, **kw):
        return {"type": "form", "step_id": step_id, "errors": errors or {}, "placeholders": description_placeholders or {}, "schema": data_schema}

    def async_create_entry(self, *, title, data, **kw):
        return {"type": "create_entry", "title": title, "data": data}

    def async_abort(self, *, reason, **kw):
        return {"type": "abort", "reason": reason}

    def add_suggested_values_to_schema(self, schema, suggested):
        return schema


class _ConfigFlow(_FlowHandler):
    async def async_set_unique_id(self, uid):
        self.unique_id = uid

    def _abort_if_unique_id_configured(self):
        pass


class _OptionsFlow(_FlowHandler):
    pass


class _Any:
    def __init__(self, *a, **k):
        pass

    def __call__(self, value):  # voluptuous treats selectors as validators
        return value

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return name


def _install_stubs() -> None:
    _mod("homeassistant")
    _mod("homeassistant.core", HomeAssistant=object, callback=lambda f: f)
    _mod("homeassistant.const", CONF_HOST="host", Platform=_Any())
    _mod("homeassistant.data_entry_flow", AbortFlow=_AbortFlow)
    _mod("homeassistant.config_entries", ConfigFlow=_ConfigFlow, OptionsFlow=_OptionsFlow, ConfigEntry=object)
    helpers = _mod("homeassistant.helpers")
    _mod("homeassistant.helpers.storage", Store=_Store)
    _mod("homeassistant.helpers.aiohttp_client", async_create_clientsession=lambda hass, **kw: hass.make_session(**kw))
    _mod(
        "homeassistant.helpers.selector",
        SelectSelector=_Any, SelectSelectorConfig=_Any, SelectSelectorMode=_Any(),
        TextSelector=_Any, TextSelectorConfig=_Any, EntitySelector=_Any, EntitySelectorConfig=_Any,
        NumberSelector=_Any, NumberSelectorConfig=_Any, NumberSelectorMode=_Any(),
    )
    helpers.selector = sys.modules["homeassistant.helpers.selector"]
    _mod("miio", MiotDevice=object)
    # The package __init__ pulls in all platforms; the tests only need the sub-modules.
    pkg = types.ModuleType(PKG)
    pkg.__path__ = [str(ROOT)]
    sys.modules[PKG] = pkg


_install_stubs()
cloud_auth = importlib.import_module(f"{PKG}.cloud_auth")
config_flow = importlib.import_module(f"{PKG}.config_flow")


# ------------------------------------------------------------------ fake aiohttp layer
class FakeCookie:
    def __init__(self, key, value, **attrs):
        self.key, self.value, self._attrs = key, value, attrs

    def get(self, name, default=None):
        return self._attrs.get(name, default)

    def __getitem__(self, name):
        return self._attrs[name]


class FakeJar:
    def __init__(self):
        self.cookies: dict[str, FakeCookie] = {}

    def update_cookies(self, cookies, response_url=None):
        for key, value in cookies.items():
            self.cookies[key] = FakeCookie(key, value)

    def filter_cookies(self, url):
        return dict(self.cookies)

    def clear(self):
        self.cookies.clear()

    def __iter__(self):
        return iter(list(self.cookies.values()))


class FakeResponse:
    def __init__(self, status=200, text="", headers=None, cookies=None, url="", body=None):
        self.status, self._text, self.headers = status, text, headers or {}
        self.cookies = {k: FakeCookie(k, v, **{"max-age": "1728000"}) for k, v in (cookies or {}).items()}
        self.url = url
        self._body = body if body is not None else text.encode()

    async def text(self):
        return self._text

    async def read(self):
        return self._body

    async def json(self):
        return json.loads(self._text)


class _Ctx:
    def __init__(self, coro):
        self._coro = coro

    async def __aenter__(self):
        return await self._coro

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, sim, **kwargs):
        self.sim, self.kwargs, self.cookie_jar, self.closed = sim, kwargs, FakeJar(), False

    def detach(self):
        self.closed = True

    def get(self, url, **kw):
        return _Ctx(self.sim.handle("GET", url, self, kw))

    def post(self, url, **kw):
        return _Ctx(self.sim.handle("POST", url, self, kw))


class FakeHass:
    def __init__(self, sim):
        self.sim = sim
        self.sessions: list[FakeSession] = []
        self.updated_entries = []
        self.tasks = []

        class _CE:
            def __init__(inner):
                inner.entry = None

            def async_get_entry(inner, entry_id):
                return inner.entry

            def async_update_entry(inner, entry, *, data=None, options=None):
                changed = (data != entry.data) or (options != entry.options)
                entry.data, entry.options = data, options
                self.updated_entries.append(entry)
                return changed

            async def async_reload(inner, entry_id):
                self.reloaded = entry_id

        self.config_entries = _CE()

    def make_session(self, **kwargs):
        session = FakeSession(self.sim, **kwargs)
        self.sessions.append(session)
        return session

    async def async_add_executor_job(self, func, *args):
        return func(*args)

    def async_create_task(self, coro):
        self.tasks.append(coro)
        coro.close()          # never scheduled in tests; avoid "never awaited" warnings
        return coro


# ----------------------------------------------------------------- Xiaomi simulator
class XiaomiSim:
    """modes: plain | captcha | captcha_2fa | 2fa | bad_password | ticket_refused | sms_only"""

    GOOD_CAPTCHA = "AbCd"
    GOOD_CODE = "123456"

    def __init__(self, mode="plain"):
        self.mode = mode
        self.calls: list[tuple[str, str]] = []
        self.ticket_retries: list[str] = []
        self.captcha_serial = 0
        self.captcha_ok = False
        self.api_status = 200
        self.logins = 0

    def count(self, needle):
        return sum(1 for _, url in self.calls if needle in url)

    def _ok(self, text, **kw):
        return FakeResponse(text="&&&START&&&" + text if kw.pop("start", True) else text, **kw)

    async def handle(self, method, url, session, kw):
        self.calls.append((method, url))
        parsed = urlparse(url)
        path = parsed.path
        params = kw.get("params") or {}
        jar = session.cookie_jar

        if path == "/pass/serviceLogin":
            return self._ok(json.dumps({"_sign": "SIGN", "code": 70016}))

        if path == "/pass/serviceLoginAuth2":
            self.logins += 1
            captcha = params.get("captCode")
            if self.mode == "bad_password":
                return self._ok(json.dumps({"code": 70016}))
            if self.mode in ("captcha", "captcha_2fa") and not (captcha == self.GOOD_CAPTCHA or self.captcha_ok):
                self.captcha_serial += 1
                return self._ok(json.dumps({"code": 87001, "captchaUrl": f"/pass/getCode?n={self.captcha_serial}"}))
            if self.mode in ("2fa", "ticket_refused", "sms_only") or self.mode == "captcha_2fa":
                self.captcha_ok = True
                ctx = "CTX"
                return self._ok(json.dumps({"notificationUrl": f"https://account.xiaomi.com/fe/service/identity/authStart?sid=xiaomiio&context={ctx}"}))
            jar.update_cookies({"userId": "123", "cUserId": "cu"})
            return self._ok(
                json.dumps({"ssecurity": SSECURITY, "location": "https://sts.api.io.mi.com/sts?a=1", "userId": "123", "cUserId": "cu"}),
                cookies={"userId": "123", "cUserId": "cu"},
            )

        if path == "/pass/getCode":
            return FakeResponse(text="", body=PNG, headers={"Content-Type": "application/octet-stream"})

        if path == "/sts" and parsed.netloc == "sts.api.io.mi.com":
            jar.update_cookies({"serviceToken": "TOKEN-" + str(self.logins), "userId": "123", "cUserId": "cu"})
            return FakeResponse(text="ok", cookies={"serviceToken": "TOKEN-" + str(self.logins)}, url=url)

        if path == "/fe/service/identity/authStart":
            return FakeResponse(text="<html/>")
        if path == "/identity/list":
            jar.update_cookies({"identity_session": "IDSESS"})
            options = [4] if self.mode == "sms_only" else [4, 8]
            return self._ok(json.dumps({"code": 0, "options": options}))
        if path == "/identity/auth/verifyEmail" and method == "GET":
            return FakeResponse(text="<html/>")
        if path == "/identity/auth/sendEmailTicket":
            assert kw["cookies"] == {"identity_session": "IDSESS"}, "identity_session must be sent explicitly"
            self.ticket_retries.append(kw["data"]["retry"])
            code = 70022 if self.mode == "ticket_refused" else 0
            return self._ok(json.dumps({"code": code}))
        if path == "/identity/auth/verifyEmail" and method == "POST":
            if kw["data"]["ticket"] != self.GOOD_CODE:
                return self._ok(json.dumps({"code": 70014, "desc": "wrong"}))
            return self._ok(json.dumps({"code": 0, "location": "https://account.xiaomi.com/identity/result/check?x=1"}))
        if path == "/identity/result/check":
            return FakeResponse(status=302, headers={"Location": "https://account.xiaomi.com/pass/serviceLoginAuth2/end?y=2"})
        if path == "/pass/serviceLoginAuth2/end":
            return FakeResponse(
                status=302,
                headers={"extension-pragma": json.dumps({"ssecurity": SSECURITY}), "Location": "https://sts.api.io.mi.com/sts?b=2"},
            )

        if "api.io.mi.com" in parsed.netloc:
            if self.api_status != 200:
                return FakeResponse(status=self.api_status, text="denied")
            return FakeResponse(text="not-encrypted-json-fallback", status=200)

        raise AssertionError(f"unexpected request {method} {url}")


@pytest.fixture(autouse=True)
def _reset_store():
    _Store._data.clear()
    yield


@pytest.fixture
def sim():
    return XiaomiSim()


@pytest.fixture
def make_hass():
    def factory(sim):
        return FakeHass(sim)

    return factory
