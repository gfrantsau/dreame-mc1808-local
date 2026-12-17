import asyncio

import pytest

from conftest import PNG, XiaomiSim, FakeHass, cloud_auth as ca


def run(coro):
    return asyncio.run(coro)


def client_for(sim, **kw):
    hass = FakeHass(sim)
    kw.setdefault("in_flow", False)
    return ca.XiaomiCloudClient(hass, "555", "user@example.com", "secret", "ru", **kw), hass


def test_plain_login_persists_session_and_device_identity():
    sim = XiaomiSim("plain")
    client, hass = client_for(sim, in_flow=True)
    run(client.async_authenticate(force=True, interactive=True))
    assert client.authenticated and client.state.service_token.startswith("TOKEN")
    # in a flow the session must not be auto-cleaned by an entry that does not exist yet
    assert hass.sessions[0].kwargs == {"auto_cleanup": False}
    # a fresh client (runtime coordinator) restores without any network call and re-uses the identity
    sim.calls.clear()
    runtime, runtime_hass = client_for(sim)
    run(runtime.async_authenticate())
    assert runtime.authenticated and sim.calls == []
    assert runtime._agent == client._agent and runtime._device_seed == client._device_seed
    assert runtime_hass.sessions[0].kwargs == {"auto_cleanup": True}   # entry unload detaches it


def test_identity_is_reused_when_relogin_is_needed():
    sim = XiaomiSim("plain")
    first, _ = client_for(sim)
    run(first.async_authenticate(force=True, interactive=True))
    second, hass2 = client_for(sim)
    run(second.async_authenticate(force=True, interactive=True))  # force => real login again
    assert second._agent == first._agent
    assert hass2.sessions[0].cookie_jar.cookies["deviceId"].value == first._device_seed


def test_captcha_wrong_then_right():
    sim = XiaomiSim("captcha")
    client, _ = client_for(sim, in_flow=True)
    with pytest.raises(ca.XiaomiCloudCaptchaRequired) as first:
        run(client.async_authenticate(force=True, interactive=True))
    assert first.value.image_data == PNG and first.value.content_type == "image/png"
    with pytest.raises(ca.XiaomiCloudCaptchaRequired) as again:           # wrong code -> new image
        run(client.async_continue_captcha("nope", first.value))
    assert "n=2" in again.value.url
    run(client.async_continue_captcha(" AbCd ", again.value))              # whitespace tolerated
    assert client.authenticated and client._pending_sign is None


def test_captcha_then_email_code_with_wrong_code_and_resend():
    sim = XiaomiSim("captcha_2fa")
    client, _ = client_for(sim, in_flow=True)
    with pytest.raises(ca.XiaomiCloudCaptchaRequired) as cap:
        run(client.async_authenticate(force=True, interactive=True))
    with pytest.raises(ca.XiaomiCloudTwoFactorRequired) as tf:
        run(client.async_continue_captcha("AbCd", cap.value))
    assert sim.ticket_retries == ["0"] and tf.value.flag == "8"
    with pytest.raises(ca.XiaomiCloudInvalidTwoFactorCode):
        run(client.async_continue_two_factor("000000", tf.value))
    with pytest.raises(ca.XiaomiCloudInvalidTwoFactorCode):
        run(client.async_continue_two_factor("   ", tf.value))
    run(client.async_resend_two_factor(tf.value))
    assert sim.ticket_retries == ["0", "1"]
    assert not client.authenticated
    run(client.async_continue_two_factor("123 456", tf.value))              # spaces tolerated
    assert client.authenticated and client.state.service_token and client.state.user_id == "123"
    assert sim.count("sendEmailTicket") == 2


def test_background_login_never_sends_email_and_latches():
    sim = XiaomiSim("2fa")
    client, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudReauthRequired) as err:
        run(client.async_authenticate())
    assert err.value.reason == "two_factor"
    assert sim.count("sendEmailTicket") == 0 and sim.count("identity/list") == 0
    calls = len(sim.calls)
    with pytest.raises(ca.XiaomiCloudReauthRequired):                      # latched: no network at all
        run(client.async_authenticate())
    assert len(sim.calls) == calls


def test_background_captcha_does_not_download_image():
    sim = XiaomiSim("captcha")
    client, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudReauthRequired) as err:
        run(client.async_authenticate())
    assert err.value.reason == "captcha" and sim.count("getCode") == 0


def test_bad_password():
    sim = XiaomiSim("bad_password")
    client, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudInvalidCredentials):
        run(client.async_authenticate(interactive=True))
    background, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudReauthRequired) as err:
        run(background.async_authenticate())
    assert err.value.reason == "credentials"


def test_unsupported_verification_and_refused_ticket():
    sim = XiaomiSim("sms_only")
    client, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudUnsupportedVerification):
        run(client.async_authenticate(interactive=True))
    assert sim.count("sendEmailTicket") == 0
    sim2 = XiaomiSim("ticket_refused")
    client2, _ = client_for(sim2)
    with pytest.raises(ca.XiaomiCloudEmailTicketError) as err:
        run(client2.async_authenticate(interactive=True))
    assert err.value.code == 70022


def test_api_auth_failure_retries_once_then_cools_down():
    sim = XiaomiSim("plain")
    client, _ = client_for(sim)
    run(client.async_authenticate(force=True, interactive=True))
    assert sim.logins == 1
    sim.api_status = 401
    with pytest.raises(ca.XiaomiCloudAuthError):
        run(client.async_execute_encrypted("/v2/home/get_interim_file_url", "{}"))
    assert sim.logins == 2                       # exactly one forced re-login, no recursion
    with pytest.raises(ca.XiaomiCloudAuthError):
        run(client.async_execute_encrypted("/v2/home/get_interim_file_url", "{}"))
    assert sim.logins == 2                       # cooldown protects the account from login spam


def test_server_error_does_not_invalidate_session():
    sim = XiaomiSim("plain")
    client, _ = client_for(sim)
    run(client.async_authenticate(force=True, interactive=True))
    sim.api_status = 500
    with pytest.raises(ca.XiaomiCloudAuthError):
        run(client.async_execute_encrypted("/x", "{}"))
    assert client.authenticated and sim.logins == 1


def test_async_get_map_surfaces_reauth_required():
    sim = XiaomiSim("2fa")
    client, _ = client_for(sim)
    with pytest.raises(ca.XiaomiCloudReauthRequired):
        run(client.async_get_map())


def test_identity_session_found_even_when_cookie_is_path_scoped():
    sim = XiaomiSim("2fa")
    client, hass = client_for(sim, in_flow=True)
    jar = None

    class ScopedJar(type(hass.make_session().cookie_jar)):
        def filter_cookies(self, url):          # Xiaomi scoped the cookie: URL matching finds nothing
            return {k: v for k, v in self.cookies.items() if k not in ("identity_session", "ick")}

    session = client._session
    scoped = ScopedJar()
    scoped.cookies = session.cookie_jar.cookies
    session.cookie_jar = scoped
    with pytest.raises(ca.XiaomiCloudTwoFactorRequired) as tf:
        run(client.async_authenticate(force=True, interactive=True))
    assert tf.value.identity_session == "IDSESS"


def test_max_age_zero_deletion_cookie_does_not_expire_the_session():
    from http.cookies import SimpleCookie
    from conftest import FakeCookie

    # real aiohttp/http.cookies Morsels, as in `response.cookies` / the cookie jar
    jar = SimpleCookie()
    jar["userId"] = ""
    jar["userId"]["max-age"] = "0"
    cookies = list(jar.values())
    day20 = ca.XiaomiCloudClient.DEFAULT_SESSION_SECONDS
    assert ca.XiaomiCloudClient._session_max_age(cookies) == day20
    # deletion marker next to the real cookie: the real lifetime wins
    assert ca.XiaomiCloudClient._session_max_age(cookies + [FakeCookie("userId", "1", **{"max-age": "604800"})]) == 604800
    # absurdly short / missing values fall back to the default
    assert ca.XiaomiCloudClient._session_max_age([FakeCookie("userId", "1", **{"max-age": "5"})]) == day20
    assert ca.XiaomiCloudClient._session_max_age([]) == day20


def test_session_after_email_code_survives_restore_even_with_deletion_cookie():
    sim = XiaomiSim("2fa")
    client, _ = client_for(sim, in_flow=True)
    with pytest.raises(ca.XiaomiCloudTwoFactorRequired) as tf:
        run(client.async_authenticate(force=True, interactive=True))
    from conftest import FakeCookie
    # Xiaomi's deletion marker is iterated first in the jar
    original = client._session.cookie_jar.__class__.__iter__
    client._session.cookie_jar.__class__.__iter__ = lambda self: iter(
        [FakeCookie("userId", "", **{"max-age": "0"})] + list(original(self))
    )
    try:
        run(client.async_continue_two_factor("123456", tf.value))
    finally:
        client._session.cookie_jar.__class__.__iter__ = original
    runtime, _ = client_for(sim)
    assert run(runtime.async_restore()) is True      # previously: "expires too soon" -> endless reauth
