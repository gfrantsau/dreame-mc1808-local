from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import json
import logging
import os
import re
from urllib.parse import parse_qs, urlparse
import random
import time
from dataclasses import dataclass, asdict
from typing import Any

from aiohttp import ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from yarl import URL
from Crypto.Cipher import ARC4

_LOGGER = logging.getLogger(__name__)

CLOUD_AUTH_STORE_VERSION = 1
SUPPORTED_SERVERS = ("ru", "de", "us", "sg", "tw", "in", "i2", "cn")


class XiaomiCloudAuthError(RuntimeError):
    """Base Xiaomi Cloud authentication error."""


class XiaomiCloudCaptchaRequired(XiaomiCloudAuthError):
    """Cloud login requires captcha verification."""

    def __init__(self, url: str, image_data: bytes, content_type: str = "image/jpeg") -> None:
        super().__init__("Xiaomi Cloud requires captcha verification")
        self.url = url
        self.image_data = image_data
        self.content_type = content_type


class XiaomiCloudTwoFactorRequired(XiaomiCloudAuthError):
    """Cloud login requires additional verification (email code)."""

    def __init__(self, url: str, headers: dict[str, str], context: str, identity_session: str, flag: str = "8") -> None:
        super().__init__("Xiaomi Cloud requires two-factor verification")
        self.url = url
        self.headers = dict(headers)
        self.context = context
        self.identity_session = identity_session
        self.flag = flag
        self.resends = 0


class XiaomiCloudInvalidCredentials(XiaomiCloudAuthError):
    """Cloud credentials are invalid."""


class XiaomiCloudInvalidTwoFactorCode(XiaomiCloudAuthError):
    """The email verification code was rejected (wrong or expired)."""


class XiaomiCloudUnsupportedVerification(XiaomiCloudAuthError):
    """Xiaomi offers only verification methods that are not supported (e.g. SMS)."""


class XiaomiCloudEmailTicketError(XiaomiCloudAuthError):
    """Xiaomi refused to send the verification email."""

    def __init__(self, code: object) -> None:
        super().__init__(f"Xiaomi refused to send the verification email (code={code})")
        self.code = code


class XiaomiCloudReauthRequired(XiaomiCloudAuthError):
    """A non-interactive login hit a challenge; the user has to log in again via a config flow.

    ``reason`` is one of ``captcha``, ``two_factor`` or ``credentials``.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(f"Xiaomi Cloud re-authentication required ({reason})")
        self.reason = reason


@dataclass(slots=True)
class XiaomiCloudAuthState:
    username: str
    server: str
    user_id: str
    c_user_id: str | None
    service_token: str
    ssecurity: str
    expiration: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "XiaomiCloudAuthState":
        return cls(
            username=str(data["username"]),
            server=str(data["server"]),
            user_id=str(data["user_id"]),
            c_user_id=(str(data["c_user_id"]) if data.get("c_user_id") else None),
            service_token=str(data["service_token"]),
            ssecurity=str(data["ssecurity"]),
            expiration=str(data["expiration"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def expires_at(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.expiration)

    def is_valid(self) -> bool:
        return self.expires_at > dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=12)


class XiaomiCloudClient:
    """Standalone Xiaomi Cloud authentication and encrypted API client.

    Authentication model
    --------------------
    * Every client owns a *dedicated* aiohttp session (its own cookie jar), so Xiaomi
      login cookies (``identity_session``, ``ick``, ``userId``...) never leak into - or
      get polluted by - Home Assistant's shared session.
    * The "device identity" (Xiaomi SDK ``deviceId`` cookie + app User-Agent) is persisted
      together with the session, so a later re-login looks like the same device to Xiaomi.
    * ``interactive=True`` logins (config / options / reauth flows) may send the e-mail
      code and fetch the captcha image. Background logins (``interactive=False``) never
      do: they raise :class:`XiaomiCloudReauthRequired` and latch, so Home Assistant can
      start a reauth flow instead of silently e-mailing the user every polling cycle.
    """

    # Minimum seconds between two forced (password) re-logins triggered by API errors.
    FORCED_RELOGIN_COOLDOWN = 300

    def __init__(
        self,
        hass: HomeAssistant,
        device_id: str,
        username: str,
        password: str,
        server: str = "ru",
        *,
        in_flow: bool = False,
    ) -> None:
        self.hass = hass
        self.device_id = str(device_id)
        self.username = username
        self.password = password
        self.server = server if server in SUPPORTED_SERVERS else "ru"
        # Inside a config flow there is no config entry whose unload would detach the
        # session, so the flow detaches it itself (see ``detach``).
        self._session = async_create_clientsession(hass, auto_cleanup=not in_flow)
        self._device_seed = self._random_text(97, 122, 6)
        self._agent = self._generate_agent()
        self._state: XiaomiCloudAuthState | None = None
        self._authenticated = False
        self._pending_sign: str | None = None
        self._reauth_reason: str | None = None
        self._restore_reason = "not checked"
        self._last_forced_login = 0.0
        self._auth_lock = asyncio.Lock()
        self._store = Store(
            hass,
            CLOUD_AUTH_STORE_VERSION,
            f"dreame_mc1808.xiaomi_cloud.{self.device_id}",
        )
        self._bootstrap_cookies()

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _random_text(start: int, end: int, length: int) -> str:
        return "".join(chr(random.randint(start, end)) for _ in range(length))

    def _generate_agent(self) -> str:
        agent_id = self._random_text(65, 69, 13)
        prefix = self._random_text(97, 122, 18)
        return f"{prefix}-{agent_id} APP/com.xiaomi.mihome APPV/10.5.201"

    def _user_agent(self) -> str:
        """Return the same Xiaomi app User-Agent throughout one login session."""
        return self._agent

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": self._agent,
            "Content-Type": "application/x-www-form-urlencoded",
        }

    def _bootstrap_cookies(self, *, clear: bool = False) -> None:
        """(Re)create the Xiaomi account SDK cookies used by Map Extractor.

        The cookies are scoped to the vendor domains and do not contain secrets.
        """
        jar = self._session.cookie_jar
        try:
            if clear:
                jar.clear()
            sdk_cookies = {
                "sdkVerdion": "accountsdk-18.8.15",
                "deviceId": self._device_seed,
            }
            jar.update_cookies(sdk_cookies, URL("https://mi.com"))
            jar.update_cookies(sdk_cookies, URL("https://xiaomi.com"))
        except (AttributeError, TypeError, ValueError):
            # Fallback for test sessions / jars without update_cookies support.
            pass

    def detach(self) -> None:
        """Release the dedicated session (used by flows, entries auto-clean themselves)."""
        try:
            if not self._session.closed:
                self._session.detach()
        except Exception:  # noqa: BLE001 - cleanup must never raise
            pass

    @property
    def state(self) -> XiaomiCloudAuthState | None:
        return self._state

    @property
    def authenticated(self) -> bool:
        return bool(self._state and self._authenticated and self._state.is_valid())

    @property
    def reauth_reason(self) -> str | None:
        return self._reauth_reason

    @staticmethod
    def _detect_image_mime(data: bytes, header: str | None) -> str:
        if data.startswith(b"\x89PNG"):
            return "image/png"
        if data.startswith(b"\xff\xd8"):
            return "image/jpeg"
        if data[:4] == b"GIF8":
            return "image/gif"
        if header:
            mime = header.split(";", 1)[0].strip().lower()
            if mime.startswith("image/"):
                return mime
        return "image/jpeg"

    # ------------------------------------------------------- persistence / restore

    async def _async_load_stored(self) -> dict[str, Any] | None:
        """Load the stored session and adopt the stored device identity (if any)."""
        stored = await self._store.async_load()
        if not isinstance(stored, dict):
            return None
        seed = stored.get("device_seed")
        agent = stored.get("agent")
        if isinstance(seed, str) and seed and isinstance(agent, str) and agent:
            if seed != self._device_seed or agent != self._agent:
                self._device_seed = seed
                self._agent = agent
                self._bootstrap_cookies()
        return stored

    async def async_restore(self) -> bool:
        stored = await self._async_load_stored()
        if stored is None:
            self._restore_reason = "no stored session"
            return False
        try:
            state = XiaomiCloudAuthState.from_dict(stored)
        except (KeyError, TypeError, ValueError):
            self._restore_reason = "stored session is unreadable"
            return False
        if state.username != self.username or state.server != self.server:
            self._restore_reason = (
                f"stored session belongs to another account/region (stored server={state.server}, "
                f"current server={self.server})"
            )
            return False
        if not state.is_valid():
            self._restore_reason = f"stored session expires too soon or is expired (expiration={state.expiration})"
            return False
        self._state = state
        self._authenticated = True
        self._reauth_reason = None
        return True

    async def _async_save_state(self) -> None:
        if not self._state:
            return
        payload = self._state.to_dict()
        payload["device_seed"] = self._device_seed
        payload["agent"] = self._agent
        await self._store.async_save(payload)

    async def _async_finish_login(self) -> None:
        if not self._state or not self._state.service_token:
            raise XiaomiCloudAuthError("Xiaomi Cloud login did not produce a complete session")
        self._authenticated = True
        self._reauth_reason = None
        self._pending_sign = None
        await self._async_save_state()
        _LOGGER.info(
            "Xiaomi Cloud login completed (server=%s, session valid until %s)",
            self.server, self._state.expiration,
        )

    # ------------------------------------------------------------ login entrypoint

    async def async_authenticate(self, force: bool = False, *, interactive: bool = False) -> None:
        """Make sure there is a valid Xiaomi Cloud session.

        ``interactive`` must only be True from config/options/reauth flows: it allows the
        login to trigger the e-mail code and captcha challenges (raising
        :class:`XiaomiCloudTwoFactorRequired` / :class:`XiaomiCloudCaptchaRequired`).
        """
        async with self._auth_lock:
            if not force and self.authenticated:
                return
            if not force and await self.async_restore():
                return
            if not interactive and self._reauth_reason:
                # Do not hammer Xiaomi (and the user's mailbox) with doomed logins.
                raise XiaomiCloudReauthRequired(self._reauth_reason)
            if not force:
                _LOGGER.warning("Xiaomi Cloud session was not reused: %s", self._restore_reason)
            await self._async_login(interactive)

    async def _async_login(self, interactive: bool) -> None:
        await self._async_load_stored()  # adopt the persisted device identity first
        _LOGGER.debug(
            "Starting Xiaomi Cloud password login (server=%s, interactive=%s)",
            self.server,
            interactive,
        )
        self._authenticated = False
        self._pending_sign = None
        # Every login attempt starts from a clean jar: stale identity_session/ick/userId
        # cookies of an earlier failed attempt would otherwise confuse Xiaomi.
        self._bootstrap_cookies(clear=True)
        sign = await self._login_step_1()
        # Some Xiaomi account responses return the final jump URL directly.
        location = sign if sign.startswith("http") else await self._login_step_2(sign, interactive=interactive)
        await self._login_step_3(location)
        await self._async_finish_login()

    async def _login_step_1(self) -> str:
        """Request the Xiaomi account login sign, matching Map Extractor's step 1."""
        url = "https://account.xiaomi.com/pass/serviceLogin?sid=xiaomiio&_json=true"
        try:
            async with self._session.get(
                url,
                cookies={"userId": self.username},
                headers={"User-Agent": self._user_agent()},
                timeout=ClientTimeout(total=20),
            ) as response:
                text = await response.text()
                status = response.status
        except Exception as err:
            raise XiaomiCloudAuthError("Xiaomi Cloud login step 1 connection failed") from err

        if status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi Cloud login step 1 returned HTTP {status}")
        try:
            payload = self._parse_json(text)
        except (json.JSONDecodeError, TypeError) as err:
            raise XiaomiCloudAuthError("Xiaomi Cloud login step 1 returned invalid JSON") from err

        sign = payload.get("_sign")
        if sign:
            return str(sign)
        # The upstream connector allows an empty sign to be passed into step 2;
        # Xiaomi also occasionally returns a direct jump URL in this field.
        location = payload.get("location")
        if location and str(location).startswith("http"):
            return str(location)
        _LOGGER.debug(
            "Xiaomi Cloud login step 1 had no _sign (response keys=%s)",
            sorted(str(key) for key in payload.keys()),
        )
        return ""

    async def _login_step_2(
        self,
        sign: str,
        captcha_code: str | None = None,
        *,
        interactive: bool,
    ) -> str:
        """Submit credentials and surface CAPTCHA/2FA challenges."""
        url = "https://account.xiaomi.com/pass/serviceLoginAuth2"
        params = {
            "sid": "xiaomiio",
            "hash": hashlib.md5(self.password.encode("utf-8")).hexdigest().upper(),
            "callback": "https://sts.api.io.mi.com/sts",
            "qs": "%3Fsid%3Dxiaomiio%26_json%3Dtrue",
            "user": self.username,
            "_sign": sign,
            "_json": "true",
        }
        if captcha_code:
            params["captCode"] = captcha_code.strip()

        try:
            async with self._session.post(
                url,
                params=params,
                headers=self._headers,
                timeout=ClientTimeout(total=20),
            ) as response:
                text = await response.text()
                status = response.status
                response_cookies = response.cookies
        except Exception as err:
            raise XiaomiCloudAuthError("Xiaomi Cloud login step 2 connection failed") from err

        if status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi Cloud login step 2 returned HTTP {status}")
        try:
            payload = self._parse_json(text)
        except (json.JSONDecodeError, TypeError) as err:
            raise XiaomiCloudAuthError("Xiaomi Cloud login step 2 returned invalid JSON") from err

        # Same challenge precedence as the upstream connector / previous releases.
        if payload.get("notificationUrl"):
            _LOGGER.debug("Xiaomi Cloud explicitly requested email/identity verification")
            if not interactive:
                self._reauth_reason = "two_factor"
                raise XiaomiCloudReauthRequired("two_factor")
            await self._begin_two_factor(str(payload["notificationUrl"]))

        if payload.get("captchaUrl"):
            _LOGGER.debug("Xiaomi Cloud explicitly requested CAPTCHA verification")
            if not interactive:
                self._reauth_reason = "captcha"
                raise XiaomiCloudReauthRequired("captcha")
            self._pending_sign = sign
            captcha_url = str(payload["captchaUrl"])
            if captcha_url.startswith("/"):
                captcha_url = "https://account.xiaomi.com" + captcha_url
            try:
                async with self._session.get(
                    captcha_url,
                    headers={"User-Agent": self._user_agent()},
                    timeout=ClientTimeout(total=20),
                ) as captcha_response:
                    image_data = await captcha_response.read()
                    captcha_status = captcha_response.status
                    captcha_type = captcha_response.headers.get("Content-Type")
            except Exception as err:
                raise XiaomiCloudAuthError("Xiaomi Cloud captcha image request failed") from err
            if captcha_status != 200 or not image_data:
                raise XiaomiCloudAuthError(
                    f"Xiaomi Cloud captcha image returned HTTP {captcha_status}"
                )
            raise XiaomiCloudCaptchaRequired(
                captcha_url, image_data, self._detect_image_mime(image_data, captcha_type)
            )

        if payload.get("ssecurity") and payload.get("location"):
            user_cookie = response_cookies.get("userId")
            max_age = self._session_max_age([user_cookie] if user_cookie is not None else [])
            expiration = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=max_age)
            response_user_cookie = response_cookies.get("userId")
            response_c_user_cookie = response_cookies.get("cUserId")
            user_id = payload.get("userId") or self._account_cookie("userId")
            if not user_id and response_user_cookie:
                user_id = response_user_cookie.value
            c_user_id = payload.get("cUserId") or self._account_cookie("cUserId")
            if not c_user_id and response_c_user_cookie:
                c_user_id = response_c_user_cookie.value
            self._state = XiaomiCloudAuthState(
                username=self.username,
                server=self.server,
                user_id=str(user_id or ""),
                c_user_id=str(c_user_id) if c_user_id else None,
                service_token="",
                ssecurity=str(payload["ssecurity"]),
                expiration=expiration.isoformat(),
            )
            return str(payload["location"])

        # Do not log the response body: Xiaomi may include sensitive account data.
        _LOGGER.warning(
            "Xiaomi Cloud rejected password login (response keys=%s, code=%s)",
            sorted(str(key) for key in payload.keys()),
            payload.get("code"),
        )
        if not interactive:
            self._reauth_reason = "credentials"
            raise XiaomiCloudReauthRequired("credentials")
        raise XiaomiCloudInvalidCredentials("Xiaomi Cloud rejected the username/password")

    async def _login_step_3(self, location: str) -> None:
        """Follow Xiaomi's STS jump and capture the serviceToken cookie."""
        try:
            async with self._session.get(
                location,
                headers={"User-Agent": self._user_agent()},
                allow_redirects=True,
                timeout=ClientTimeout(total=20),
            ) as response:
                await response.text()
                status = response.status
                final_url = str(response.url)
                service_cookie = response.cookies.get("serviceToken")
                if service_cookie is None:
                    service_cookie = self._session.cookie_jar.filter_cookies(final_url).get("serviceToken")
                user_cookie = self._session.cookie_jar.filter_cookies("https://account.xiaomi.com").get("userId")
                c_user_cookie = self._session.cookie_jar.filter_cookies("https://account.xiaomi.com").get("cUserId")
        except Exception as err:
            raise XiaomiCloudAuthError("Xiaomi Cloud STS redirect failed") from err

        if status != 200 or service_cookie is None:
            raise XiaomiCloudAuthError(
                f"Xiaomi Cloud STS redirect did not set serviceToken (HTTP {status})"
            )
        if not self._state:
            raise XiaomiCloudAuthError("Xiaomi Cloud session state was not initialized")
        self._state.service_token = service_cookie.value
        if user_cookie:
            self._state.user_id = user_cookie.value
        if c_user_cookie:
            self._state.c_user_id = c_user_cookie.value

    # -------------------------------------------------------------------- captcha

    async def async_continue_captcha(self, code: str, challenge: XiaomiCloudCaptchaRequired) -> None:
        """Continue Xiaomi login after captcha verification.

        Raises :class:`XiaomiCloudCaptchaRequired` again (with a fresh image) when the
        code was wrong, or :class:`XiaomiCloudTwoFactorRequired` when Xiaomi additionally
        wants the e-mail code.
        """
        code = (code or "").strip()
        if not code:
            raise XiaomiCloudCaptchaRequired(challenge.url, challenge.image_data, challenge.content_type)
        async with self._auth_lock:
            if not self._pending_sign:
                raise XiaomiCloudAuthError("Xiaomi Cloud captcha session is no longer available")
            location = await self._login_step_2(self._pending_sign, captcha_code=code, interactive=True)
            await self._login_step_3(location)
            await self._async_finish_login()

    # ------------------------------------------------------------------ e-mail 2FA

    DEFAULT_SESSION_SECONDS = 20 * 24 * 60 * 60

    @classmethod
    def _session_max_age(cls, cookies) -> int:
        """Longest positive ``max-age`` of any ``userId`` cookie, else 20 days.

        Xiaomi also sends ``userId=; Max-Age=0`` (a deletion marker); that must never be
        mistaken for the session lifetime.
        """
        best = 0
        for cookie in cookies:
            try:
                if cookie.key != "userId":
                    continue
                value = int(cookie.get("max-age") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            best = max(best, value)
        return best if best >= 3600 else cls.DEFAULT_SESSION_SECONDS

    def _account_cookie(self, name: str) -> str:
        """Find a Xiaomi cookie by name, whatever domain/path Xiaomi scoped it to."""
        jar = self._session.cookie_jar
        for url in (
            "https://account.xiaomi.com",
            "https://account.xiaomi.com/identity/list",
            "https://account.xiaomi.com/identity/auth/verifyEmail",
            "https://account.xiaomi.com/fe/service/identity/authStart",
        ):
            try:
                cookie = jar.filter_cookies(url).get(name)
            except Exception:  # noqa: BLE001
                cookie = None
            if cookie and cookie.value:
                return cookie.value
        # Path/domain-scoped cookies do not match the URLs above: scan the whole jar.
        try:
            for cookie in jar:
                if cookie.key == name and cookie.value:
                    return cookie.value
        except Exception:  # noqa: BLE001
            pass
        return ""

    def _jar_cookie_names(self) -> list[str]:
        try:
            return sorted({cookie.key for cookie in self._session.cookie_jar})
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _pick_verification_flag(list_payload: dict[str, Any]) -> str:
        """Choose the Xiaomi identity verification flag (8 = e-mail)."""
        # Xiaomi identity/list can expose options as a list or a mapping.
        nested_data = list_payload.get("data")
        nested_options = nested_data.get("options", []) if isinstance(nested_data, dict) else []
        raw_options = list_payload.get("options") or nested_options
        if isinstance(raw_options, dict):
            option_values = [str(value) for value in raw_options.values()]
            option_keys = [str(key) for key in raw_options.keys()]
        elif isinstance(raw_options, list):
            option_values = [
                str(item.get("flag") or item.get("value") or item.get("id")) if isinstance(item, dict) else str(item)
                for item in raw_options
            ]
            option_keys = []
        else:
            option_values, option_keys = [], []
        candidates = option_values + option_keys
        lowered = [item.lower() for item in candidates]
        if "8" in candidates or any("email" in item or "mail" in item for item in lowered):
            return "8"
        if not candidates:
            return str(list_payload.get("flag") or list_payload.get("defaultFlag") or "8")
        return str(list_payload.get("flag") or list_payload.get("defaultFlag") or candidates[0])

    async def _begin_two_factor(self, notification_url: str) -> None:
        """Start Xiaomi email verification and preserve its identity session.

        Always raises: :class:`XiaomiCloudTwoFactorRequired` on success.
        """
        headers = {
            "User-Agent": self._user_agent(),
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://account.xiaomi.com",
            "Referer": notification_url,
        }
        seen: dict[str, str] = {}

        def remember(resp) -> None:
            try:
                for key, morsel in resp.cookies.items():
                    if morsel.value:
                        seen[key] = morsel.value
            except Exception:  # noqa: BLE001
                pass

        try:
            async with self._session.get(
                notification_url, headers=headers, timeout=ClientTimeout(total=20)
            ) as response:
                await response.read()
                remember(response)

            query = parse_qs(urlparse(notification_url).query)
            context_values = query.get("context")
            if not context_values:
                raise XiaomiCloudAuthError("Xiaomi Cloud 2FA response has no context")
            context = context_values[0]

            async with self._session.get(
                "https://account.xiaomi.com/identity/list",
                params={"sid": "xiaomiio", "context": context, "_locale": "en_US"},
                headers=headers,
                timeout=ClientTimeout(total=20),
            ) as response:
                list_text = await response.text()
                list_status = response.status
                remember(response)
            if list_status != 200:
                raise XiaomiCloudAuthError(f"Xiaomi identity/list returned HTTP {list_status}")
            list_payload = self._parse_json(list_text)

            identity_session = self._account_cookie("identity_session") or seen.get("identity_session", "")
            if not identity_session:
                _LOGGER.warning(
                    "Xiaomi identity/list set no identity_session (cookie names in jar=%s, in responses=%s, "
                    "response keys=%s)",
                    self._jar_cookie_names(),
                    sorted(seen),
                    sorted(str(k) for k in list_payload) if isinstance(list_payload, dict) else type(list_payload).__name__,
                )
                raise XiaomiCloudAuthError("Xiaomi identity/list did not establish identity_session")
            identity_cookies = {"identity_session": identity_session}

            flag = self._pick_verification_flag(list_payload)
            if flag != "8":
                raise XiaomiCloudUnsupportedVerification(
                    f"Xiaomi Cloud requires unsupported verification method flag={flag}"
                )

            identity_params = {
                "_flag": flag,
                "_json": "true",
                "sid": "xiaomiio",
                "context": context,
                "mask": "0",
                "_locale": "en_US",
            }
            bind_headers = {**headers, "Referer": "https://account.xiaomi.com/identity/list"}
            # GET binds the email channel to the current identity session.
            async with self._session.get(
                "https://account.xiaomi.com/identity/auth/verifyEmail",
                params=identity_params,
                headers=bind_headers,
                cookies=identity_cookies,
                timeout=ClientTimeout(total=20),
            ) as response:
                await response.text()
                bind_status = response.status
            if bind_status != 200:
                raise XiaomiCloudAuthError(f"Xiaomi verifyEmail bind returned HTTP {bind_status}")

            challenge = XiaomiCloudTwoFactorRequired(
                notification_url, headers, context, identity_session, flag
            )
            await self._send_email_ticket(challenge, retry=0)
            _LOGGER.debug(
                "Xiaomi email verification ticket requested (identity_session present; cookie names only=%s)",
                sorted(cookie.key for cookie in self._session.cookie_jar),
            )
        except XiaomiCloudAuthError:
            raise
        except Exception as err:
            raise XiaomiCloudAuthError("Unable to start Xiaomi email verification") from err
        raise challenge

    async def _send_email_ticket(self, challenge: XiaomiCloudTwoFactorRequired, *, retry: int) -> None:
        send_params = {
            "_dc": str(int(time.time() * 1000)),
            "sid": "xiaomiio",
            "context": challenge.context,
            "mask": "0",
            "_locale": "en_US",
        }
        send_data = {
            "retry": str(retry),
            "icode": "",
            "_json": "true",
            "ick": self._account_cookie("ick"),
        }
        async with self._session.post(
            "https://account.xiaomi.com/identity/auth/sendEmailTicket",
            params=send_params,
            data=send_data,
            headers={
                **challenge.headers,
                "Referer": "https://account.xiaomi.com/identity/auth/verifyEmail",
            },
            cookies={"identity_session": challenge.identity_session},
            timeout=ClientTimeout(total=20),
        ) as response:
            send_text = await response.text()
            send_status = response.status
        if send_status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi sendEmailTicket returned HTTP {send_status}")
        try:
            send_payload = self._parse_json(send_text)
        except (json.JSONDecodeError, TypeError):
            send_payload = {}
        send_code = send_payload.get("code")
        if send_code not in (None, 0, "0"):
            raise XiaomiCloudEmailTicketError(send_code)

    async def async_resend_two_factor(self, challenge: XiaomiCloudTwoFactorRequired) -> None:
        """Ask Xiaomi to send a new e-mail code for an already started verification."""
        async with self._auth_lock:
            challenge.resends += 1
            try:
                await self._send_email_ticket(challenge, retry=challenge.resends)
            except XiaomiCloudAuthError:
                raise
            except Exception as err:
                raise XiaomiCloudAuthError("Unable to resend the Xiaomi verification email") from err

    async def async_continue_two_factor(self, code: str, challenge: XiaomiCloudTwoFactorRequired) -> None:
        """Finish email 2FA using the same identity session that sent the ticket.

        Raises :class:`XiaomiCloudInvalidTwoFactorCode` when Xiaomi rejects the code, so the
        flow can ask again (the same challenge stays usable).
        """
        code = (code or "").strip().replace(" ", "")
        if not code:
            raise XiaomiCloudInvalidTwoFactorCode("Empty Xiaomi verification code")
        async with self._auth_lock:
            try:
                await self._async_verify_two_factor(code, challenge)
            except XiaomiCloudAuthError:
                raise
            except Exception as err:  # noqa: BLE001 - keep flows free of raw aiohttp errors
                raise XiaomiCloudAuthError("Xiaomi email verification failed") from err

    async def _async_verify_two_factor(self, code: str, challenge: XiaomiCloudTwoFactorRequired) -> None:
        headers = {
            **challenge.headers,
            "Referer": "https://account.xiaomi.com/identity/auth/sendEmailTicket",
            "Origin": "https://account.xiaomi.com",
        }
        identity_cookies = {"identity_session": challenge.identity_session}
        flag = challenge.flag
        context = challenge.context
        ick = self._account_cookie("ick")
        verify_params = {
            "_flag": flag,
            "_json": "true",
            "sid": "xiaomiio",
            "context": context,
            "mask": "0",
            "_locale": "en_US",
        }
        verify_data = {
            "_flag": flag,
            "ticket": code,
            "trust": "false",
            "_json": "true",
            "ick": ick,
        }
        try:
            async with self._session.post(
                "https://account.xiaomi.com/identity/auth/verifyEmail",
                params=verify_params,
                data=verify_data,
                headers=headers,
                cookies=identity_cookies,
                timeout=ClientTimeout(total=20),
            ) as response:
                raw_text = await response.text()
                status = response.status
                response_headers = dict(response.headers)
        except Exception as err:
            raise XiaomiCloudAuthError("Xiaomi email verification request failed") from err

        if status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi verifyEmail returned HTTP {status}")
        try:
            payload = self._parse_json(raw_text)
        except (json.JSONDecodeError, TypeError):
            payload = {}

        response_code = payload.get("code")
        if response_code not in (None, 0, "0", 2, "2"):
            raise XiaomiCloudInvalidTwoFactorCode(
                f"Xiaomi rejected the email verification (code={response_code})"
            )

        finish_loc = payload.get("location") or response_headers.get("Location")
        if not finish_loc:
            match = re.search(
                r'https://account\.xiaomi\.com/identity/result/check\?[^"\']+',
                raw_text,
            )
            if match:
                finish_loc = match.group(0)

        if not finish_loc:
            async with self._session.get(
                "https://account.xiaomi.com/identity/result/check",
                params={"sid": "xiaomiio", "context": context, "_locale": "en_US"},
                headers=headers,
                cookies=identity_cookies,
                allow_redirects=False,
                timeout=ClientTimeout(total=20),
            ) as response:
                await response.read()
                if response.status in (301, 302, 303, 307, 308):
                    finish_loc = response.headers.get("Location")

        if not finish_loc:
            raise XiaomiCloudAuthError(
                "Xiaomi accepted the email code but returned no completion redirect"
            )

        if "identity/result/check" in str(finish_loc):
            async with self._session.get(
                finish_loc,
                headers=headers,
                cookies=identity_cookies,
                allow_redirects=False,
                timeout=ClientTimeout(total=20),
            ) as response:
                await response.read()
                finish_loc = response.headers.get("Location")
        if not finish_loc:
            raise XiaomiCloudAuthError("Xiaomi did not return the auth completion URL")

        async with self._session.get(
            finish_loc,
            headers=headers,
            cookies=identity_cookies,
            allow_redirects=False,
            timeout=ClientTimeout(total=20),
        ) as response:
            finish_text = await response.text()
            finish_status = response.status
            finish_headers = dict(response.headers)
        if finish_status == 200 and "Xiaomi Account - Tips" in finish_text:
            async with self._session.get(
                finish_loc,
                headers=headers,
                cookies=identity_cookies,
                allow_redirects=False,
                timeout=ClientTimeout(total=20),
            ) as response:
                finish_text = await response.text()
                finish_status = response.status
                finish_headers = dict(response.headers)
        if finish_status not in (200, 301, 302, 303, 307, 308):
            raise XiaomiCloudAuthError(
                f"Xiaomi auth completion returned HTTP {finish_status}"
            )

        extension = finish_headers.get("extension-pragma")
        ssecurity = None
        if extension:
            try:
                ssecurity = json.loads(extension).get("ssecurity")
            except (json.JSONDecodeError, TypeError):
                pass
        if not ssecurity:
            raise XiaomiCloudAuthError(
                "Xiaomi auth completion did not provide ssecurity"
            )

        sts_url = finish_headers.get("Location")
        if not sts_url and finish_text:
            index = finish_text.find("https://sts.api.io.mi.com/sts")
            if index >= 0:
                sts_url = finish_text[index : index + 500].split('"', 1)[0]
        if not sts_url:
            raise XiaomiCloudAuthError("Xiaomi auth completion did not provide an STS URL")

        async with self._session.get(
            sts_url,
            headers=headers,
            allow_redirects=True,
            timeout=ClientTimeout(total=20),
        ) as response:
            await response.text()
            sts_status = response.status
            sts_url_final = str(response.url)
            sts_response_cookies = response.cookies
        if sts_status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi STS returned HTTP {sts_status}")

        service_cookie = self._session.cookie_jar.filter_cookies(sts_url_final).get("serviceToken")
        if service_cookie is None:
            service_cookie = sts_response_cookies.get("serviceToken")
        service_token = service_cookie.value if service_cookie else ""
        if not service_token:
            raise XiaomiCloudAuthError("Xiaomi STS response did not set serviceToken")

        user_cookie = self._session.cookie_jar.filter_cookies("https://account.xiaomi.com").get("userId") or self._session.cookie_jar.filter_cookies("https://sts.api.io.mi.com").get("userId")
        c_user_cookie = self._session.cookie_jar.filter_cookies("https://account.xiaomi.com").get("cUserId") or self._session.cookie_jar.filter_cookies("https://sts.api.io.mi.com").get("cUserId")
        user_id = user_cookie.value if user_cookie else ""
        if not user_id:
            raise XiaomiCloudAuthError("Xiaomi 2FA session did not preserve userId")

        max_age = self._session_max_age(self._session.cookie_jar)
        expiration = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=max_age)
        self._state = XiaomiCloudAuthState(
            username=self.username,
            server=self.server,
            user_id=user_id,
            c_user_id=c_user_cookie.value if c_user_cookie else None,
            service_token=service_token,
            ssecurity=str(ssecurity),
            expiration=expiration.isoformat(),
        )
        await self._async_finish_login()
        _LOGGER.debug("Xiaomi Cloud email verification completed successfully")

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        return json.loads(text.replace("&&&START&&&", ""))

    @staticmethod
    def _nonce() -> str:
        raw = os.urandom(8) + int(time.time() * 1000 / 60000).to_bytes(4, "big")
        return base64.b64encode(raw).decode()

    @staticmethod
    def _signed_nonce(ssecurity: str, nonce: str) -> str:
        raw = hashlib.sha256(base64.b64decode(ssecurity) + base64.b64decode(nonce)).digest()
        return base64.b64encode(raw).decode()

    @staticmethod
    def _enc_signature(url: str, method: str, signed_nonce: str, params: dict[str, str]) -> str:
        parts = [method.upper(), url.split("com", 1)[1].replace("/app/", "/")]
        parts.extend(f"{key}={value}" for key, value in params.items())
        parts.append(signed_nonce)
        return base64.b64encode(hashlib.sha1("&".join(parts).encode()).digest()).decode()

    @staticmethod
    def _encrypt_rc4(password: str, payload: str) -> str:
        cipher = ARC4.new(base64.b64decode(password))
        cipher.encrypt(bytes(1024))
        return base64.b64encode(cipher.encrypt(payload.encode())).decode()

    @staticmethod
    def _decrypt_rc4(password: str, payload: str) -> bytes:
        cipher = ARC4.new(base64.b64decode(password))
        cipher.encrypt(bytes(1024))
        return cipher.encrypt(base64.b64decode(payload))

    @classmethod
    def _encrypted_params(cls, url: str, signed_nonce: str, nonce: str, params: dict[str, str], ssecurity: str) -> dict[str, str]:
        params = dict(params)
        params["rc4_hash__"] = cls._enc_signature(url, "POST", signed_nonce, params)
        for key, value in list(params.items()):
            params[key] = cls._encrypt_rc4(signed_nonce, value)
        params.update({
            "signature": cls._enc_signature(url, "POST", signed_nonce, params),
            "ssecurity": ssecurity,
            "_nonce": nonce,
        })
        return params

    def _api_base(self) -> str:
        return "https://api.io.mi.com/app" if self.server == "cn" else f"https://{self.server}.api.io.mi.com/app"

    @staticmethod
    def _is_auth_failure(payload: dict[str, Any]) -> bool:
        if payload.get("code") in (401, 403):
            return True
        message = str(payload.get("message") or payload.get("desc") or "").lower()
        return "auth err" in message

    async def _async_forced_relogin(self) -> None:
        """Non-interactive password re-login after the API rejected the session."""
        now = time.monotonic()
        if self._last_forced_login and now - self._last_forced_login < self.FORCED_RELOGIN_COOLDOWN:
            raise XiaomiCloudAuthError("Xiaomi Cloud rejected the session again right after a re-login")
        self._last_forced_login = now
        self._authenticated = False
        await self.async_authenticate(force=True)

    async def async_execute_encrypted(self, path: str, data: str, *, _retry: bool = True) -> dict[str, Any]:
        await self.async_authenticate()
        if not self._state:
            raise XiaomiCloudAuthError("Xiaomi Cloud session is not initialized")
        url = f"{self._api_base()}{path}"
        nonce = self._nonce()
        signed_nonce = self._signed_nonce(self._state.ssecurity, nonce)
        fields = self._encrypted_params(url, signed_nonce, nonce, {"data": data}, self._state.ssecurity)
        cookies = {
            "userId": self._state.user_id,
            "cUserId": self._state.c_user_id or "",
            "yetAnotherServiceToken": self._state.service_token,
            "serviceToken": self._state.service_token,
            "locale": "en_GB",
        }
        headers = {
            "Accept-Encoding": "identity",
            "User-Agent": self._user_agent(),
            "Content-Type": "application/x-www-form-urlencoded",
            "x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2",
            "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4",
        }
        try:
            async with self._session.post(
                url,
                headers=headers,
                cookies=cookies,
                params=fields,
                timeout=ClientTimeout(total=20),
            ) as response:
                text = await response.text()
                status = response.status
        except Exception as err:
            # A network blip must not throw away a perfectly good session.
            raise XiaomiCloudAuthError("Xiaomi Cloud API request failed") from err

        if status in (401, 403):
            _LOGGER.warning("Xiaomi Cloud API %s rejected the session (HTTP %s)", path, status)
            return await self._async_retry_after_auth_failure(path, data, _retry)
        if status != 200:
            raise XiaomiCloudAuthError(f"Xiaomi Cloud API returned HTTP {status}")

        try:
            decoded = self._decrypt_rc4(self._signed_nonce(self._state.ssecurity, fields["_nonce"]), text)
            payload = json.loads(decoded.decode())
        except Exception as err:
            _LOGGER.debug("Unable to decrypt Xiaomi Cloud response: %s", err)
            try:
                payload = self._parse_json(text)
            except (json.JSONDecodeError, TypeError) as parse_err:
                raise XiaomiCloudAuthError("Xiaomi Cloud API returned an unreadable response") from parse_err

        if isinstance(payload, dict) and self._is_auth_failure(payload):
            _LOGGER.warning(
                "Xiaomi Cloud API %s rejected the session (code=%s, message=%s)",
                path, payload.get("code"), payload.get("message") or payload.get("desc"),
            )
            return await self._async_retry_after_auth_failure(path, data, _retry)
        if isinstance(payload, dict) and payload.get("code") not in (None, 0):
            _LOGGER.debug("Xiaomi Cloud API %s returned code=%s message=%s", path, payload.get("code"), payload.get("message"))
        return payload

    async def _async_retry_after_auth_failure(self, path: str, data: str, retry: bool) -> dict[str, Any]:
        if not retry:
            self._authenticated = False
            raise XiaomiCloudAuthError("Xiaomi Cloud rejected the refreshed session")
        await self._async_forced_relogin()
        return await self.async_execute_encrypted(path, data, _retry=False)

    async def async_get_map(self, map_name: str = "0", object_name: str | None = None) -> bytes:
        await self.async_authenticate()
        if not self._state:
            raise XiaomiCloudAuthError("Xiaomi Cloud session is not initialized")
        obj_name = object_name or f"{self._state.user_id}/{self.device_id}/{map_name}"
        payload = json.dumps({"obj_name": obj_name}, separators=(",", ":"))
        for path in (
            "/v2/home/get_interim_file_url",
            "/v2/home/get_interim_file_url_pro",
        ):
            try:
                result = await self.async_execute_encrypted(path, payload)
                url = result.get("result", {}).get("url")
                if not url:
                    continue
                async with self._session.get(url, timeout=ClientTimeout(total=20)) as response:
                    if response.status == 200:
                        return await response.read()
            except XiaomiCloudReauthRequired:
                raise  # must reach the coordinator so it can start a reauth flow
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Dreame map endpoint failed: %s", path)
                _LOGGER.debug("%s", err)
        raise XiaomiCloudAuthError("Unable to download Dreame map from Xiaomi Cloud")
