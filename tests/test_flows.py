import asyncio
import base64
import types

import pytest

from conftest import FakeHass, XiaomiSim, cloud_auth as ca, config_flow as cf


def run(coro):
    return asyncio.run(coro)


class FakeMc:
    def __init__(self, host, token):
        self.host = host

    def info(self):
        return types.SimpleNamespace(model="dreame.vacuum.mc1808")

    def cloud_device_id(self):
        return "555"


@pytest.fixture(autouse=True)
def _patch_client(monkeypatch):
    monkeypatch.setattr(cf, "Mc1808Client", FakeMc)


def new_flow(sim, cls=None):
    flow = (cls or cf.ConfigFlow)()
    flow.hass = FakeHass(sim)
    flow.context = {}
    return flow


OPTIONS = {
    "cloud_username": " user@example.com ",
    "cloud_password": "secret",
    "cloud_server": "ru",
    "poll_interval": 10,
}


def test_new_setup_captcha_then_email_code_creates_entry_and_session_is_found_at_runtime():
    sim = XiaomiSim("captcha_2fa")
    flow = new_flow(sim)
    form = run(flow.async_step_user({"host": "1.2.3.4", "token": "a" * 32}))
    assert form["step_id"] == "options"

    form = run(flow.async_step_options(dict(OPTIONS)))
    assert form["step_id"] == "cloud_captcha"
    assert form["placeholders"]["captcha_mime"] == "image/png"
    assert base64.b64decode(form["placeholders"]["captcha_image"]).startswith(b"\x89PNG")

    form = run(flow.async_step_cloud_captcha({"captcha_code": "wrong"}))
    assert form["step_id"] == "cloud_captcha" and form["errors"] == {"captcha_code": "invalid_captcha"}

    form = run(flow.async_step_cloud_captcha({"captcha_code": "AbCd"}))
    assert form["step_id"] == "cloud_two_factor"

    form = run(flow.async_step_cloud_two_factor({"two_factor_code": "000000", "resend_code": False}))
    assert form["step_id"] == "cloud_two_factor" and form["errors"] == {"base": "invalid_two_factor"}

    form = run(flow.async_step_cloud_two_factor({"two_factor_code": "", "resend_code": True}))
    assert form["errors"] == {} and "new code" in form["placeholders"]["resent"]
    assert sim.ticket_retries == ["0", "1"]

    form = run(flow.async_step_cloud_two_factor({"two_factor_code": "", "resend_code": False}))
    assert form["errors"] == {"two_factor_code": "invalid_two_factor"}

    entry = run(flow.async_step_cloud_two_factor({"two_factor_code": "123456", "resend_code": False}))
    assert entry["type"] == "create_entry"
    assert entry["data"]["cloud_username"] == "user@example.com"      # stripped
    assert entry["data"]["host"] == "1.2.3.4"

    flow.async_remove()
    assert all(s.closed for s in flow.hass.sessions)                    # flow session released

    # runtime coordinator: same device id key -> session restored, no new Xiaomi login
    sim.calls.clear()
    runtime = ca.XiaomiCloudClient(FakeHass(sim), FakeMc("1.2.3.4", "x").cloud_device_id(), "user@example.com", "secret", "ru")
    run(runtime.async_authenticate())
    assert runtime.authenticated and sim.calls == []


def test_setup_with_wrong_password_shows_invalid_auth_and_keeps_form():
    sim = XiaomiSim("bad_password")
    flow = new_flow(sim)
    run(flow.async_step_user({"host": "1.2.3.4", "token": "a" * 32}))
    form = run(flow.async_step_options(dict(OPTIONS)))
    assert form["step_id"] == "options" and form["errors"] == {"base": "invalid_auth"}


def test_setup_unsupported_sms_only():
    sim = XiaomiSim("sms_only")
    flow = new_flow(sim)
    run(flow.async_step_user({"host": "1.2.3.4", "token": "a" * 32}))
    form = run(flow.async_step_options(dict(OPTIONS)))
    assert form["errors"] == {"base": "unsupported_verification"}


def test_lost_session_aborts_instead_of_crashing():
    flow = new_flow(XiaomiSim())
    assert run(flow.async_step_cloud_captcha({"captcha_code": "x"}))["type"] == "abort"
    assert run(flow.async_step_cloud_two_factor({"two_factor_code": "1"}))["type"] == "abort"


def entry_stub():
    return types.SimpleNamespace(
        entry_id="e1",
        data={"host": "1.2.3.4", "token": "a" * 32, "cloud_username": "user@example.com", "cloud_password": "old", "cloud_server": "ru"},
        options={"poll_interval": 10},
    )


def test_reauth_flow_updates_data_and_options_and_finishes():
    sim = XiaomiSim("2fa")
    flow = new_flow(sim)
    entry = entry_stub()
    flow.hass.config_entries.entry = entry
    flow.context = {"entry_id": "e1"}
    form = run(flow.async_step_reauth(dict(entry.data)))
    assert form["step_id"] == "reauth_confirm" and form["placeholders"]["host"] == "1.2.3.4"

    form = run(flow.async_step_reauth_confirm({"cloud_username": "user@example.com", "cloud_password": "newpass", "cloud_server": "ru"}))
    assert form["step_id"] == "cloud_two_factor"
    result = run(flow.async_step_cloud_two_factor({"two_factor_code": "123456", "resend_code": False}))
    assert result == {"type": "abort", "reason": "reauth_successful"}
    assert entry.data["cloud_password"] == "newpass"
    assert "cloud_password" not in entry.options                         # creds never stored in options
    assert entry.options["poll_interval"] == 10                          # unrelated options untouched


def test_reauth_with_unchanged_credentials_still_reloads_entry():
    sim = XiaomiSim("plain")
    flow = new_flow(sim)
    entry = entry_stub()
    entry.data["cloud_password"] = "same"
    flow.hass.config_entries.entry = entry
    flow.context = {"entry_id": "e1"}
    run(flow.async_step_reauth({}))
    result = run(flow.async_step_reauth_confirm({"cloud_username": "user@example.com", "cloud_password": "same", "cloud_server": "ru"}))
    assert result["reason"] == "reauth_successful" and len(flow.hass.tasks) == 1


def test_options_flow_skips_xiaomi_login_when_account_is_unchanged():
    sim = XiaomiSim("plain")
    # an earlier login stored a valid session
    seed = ca.XiaomiCloudClient(FakeHass(sim), "555", "user@example.com", "old", "ru")
    run(seed.async_authenticate(force=True, interactive=True))
    sim.calls.clear()

    entry = entry_stub()
    flow = new_flow(sim, lambda: cf.OptionsFlow(entry))
    submit = {"poll_interval": 30, "cloud_username": "user@example.com", "cloud_password": "old", "cloud_server": "ru"}
    result = run(flow.async_step_init(dict(submit)))
    assert result["type"] == "create_entry" and result["data"]["poll_interval"] == 30
    assert sim.calls == []                                               # no captcha/e-mail roulette for a poll-interval tweak

    flow2 = new_flow(sim, lambda: cf.OptionsFlow(entry))
    result = run(flow2.async_step_init({**submit, "cloud_password": "changed"}))
    assert result["type"] == "create_entry" and sim.logins == 2          # new password is really verified


def test_options_flow_captcha_step_is_reachable():
    sim = XiaomiSim("captcha")
    entry = entry_stub()
    flow = new_flow(sim, lambda: cf.OptionsFlow(entry))
    form = run(flow.async_step_init({"poll_interval": 10, "cloud_username": "u@x.y", "cloud_password": "p", "cloud_server": "ru"}))
    assert form["step_id"] == "cloud_captcha" and form["placeholders"]["captcha_image"]
    done = run(flow.async_step_cloud_captcha({"captcha_code": "AbCd"}))
    assert done["type"] == "create_entry"
    assert entry.data["cloud_username"] == "u@x.y"                       # creds written to data
    assert "cloud_username" not in done["data"]                          # options carry only the interval


def test_poll_interval_from_number_box_is_stored_as_clamped_int():
    sim = XiaomiSim("plain")
    flow = new_flow(sim)
    run(flow.async_step_user({"host": "1.2.3.4", "token": "a" * 32}))
    result = run(flow.async_step_options({**OPTIONS, "poll_interval": 7.0}))
    assert result["type"] == "create_entry" and result["data"]["poll_interval"] == 7
    assert isinstance(result["data"]["poll_interval"], int)

    assert cf._clean_poll_interval(1) == 5 and cf._clean_poll_interval(999.4) == 120
    assert cf._clean_poll_interval("abc") == 10 and cf._clean_poll_interval(None) == 10
