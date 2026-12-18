from __future__ import annotations

import base64
import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers import selector

from .client import Mc1808Client
from .cloud_auth import (
    SUPPORTED_SERVERS,
    XiaomiCloudAuthError,
    XiaomiCloudCaptchaRequired,
    XiaomiCloudClient,
    XiaomiCloudEmailTicketError,
    XiaomiCloudInvalidCredentials,
    XiaomiCloudInvalidTwoFactorCode,
    XiaomiCloudTwoFactorRequired,
    XiaomiCloudUnsupportedVerification,
)
from .const import (
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_SERVER,
    CONF_CLOUD_USERNAME,
    CONF_POLL_INTERVAL,
    CONF_TOKEN,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
    MODEL,
)


_LOGGER = logging.getLogger(__name__)

CONF_CAPTCHA_CODE = "captcha_code"
CONF_TWO_FACTOR_CODE = "two_factor_code"
CONF_RESEND_CODE = "resend_code"

_CLOUD_KEYS = (CONF_CLOUD_USERNAME, CONF_CLOUD_PASSWORD, CONF_CLOUD_SERVER)


def _server_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": value, "label": value.upper()} for value in SUPPORTED_SERVERS],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _poll_interval_selector() -> selector.NumberSelector:
    """Plain number box with a unit, instead of an unlabeled slider."""
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=MIN_POLL_INTERVAL,
            max=MAX_POLL_INTERVAL,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _clean_poll_interval(value: Any) -> int:
    """NumberSelector yields floats; store a whole number inside the allowed range."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = DEFAULT_POLL_INTERVAL
    return max(MIN_POLL_INTERVAL, min(MAX_POLL_INTERVAL, number))


def _password_selector() -> selector.TextSelector:
    return selector.TextSelector(selector.TextSelectorConfig(type="password"))


def _entry_value(entry: config_entries.ConfigEntry, key: str, default: Any = "") -> Any:
    """Credentials live in entry.data; options only carry behavioural settings."""
    return entry.data.get(key, entry.options.get(key, default))


class _CloudAuthFlowMixin:
    """Xiaomi Cloud login shared by the config, options and reauth flows.

    password  ->  (captcha image code)  ->  (code from the Xiaomi e-mail)  ->  done

    Each flow only has to implement :meth:`_async_cloud_login_done`.
    """

    def _init_cloud_auth(self) -> None:
        self._cloud_client: XiaomiCloudClient | None = None
        self._captcha_challenge: XiaomiCloudCaptchaRequired | None = None
        self._two_factor_challenge: XiaomiCloudTwoFactorRequired | None = None
        self._pending_cloud_data: dict[str, Any] = {}
        self._two_factor_resent = False

    # ----------------------------------------------------------------- lifecycle

    def _detach_cloud_client(self) -> None:
        if self._cloud_client is not None:
            self._cloud_client.detach()
            self._cloud_client = None

    @callback
    def async_remove(self) -> None:
        """The flow is finished or was aborted: release the dedicated Xiaomi session."""
        self._detach_cloud_client()
        parent = super()
        if hasattr(parent, "async_remove"):
            parent.async_remove()

    async def _async_cloud_login_done(self):  # pragma: no cover - implemented by flows
        raise NotImplementedError

    # --------------------------------------------------------------------- login

    @staticmethod
    def _login_error_key(err: Exception) -> str:
        if isinstance(err, XiaomiCloudInvalidCredentials):
            return "invalid_auth"
        if isinstance(err, XiaomiCloudUnsupportedVerification):
            return "unsupported_verification"
        if isinstance(err, XiaomiCloudEmailTicketError):
            return "email_ticket_failed"
        if isinstance(err, XiaomiCloudAuthError):
            _LOGGER.warning("Xiaomi Cloud authentication failed: %s", err)
        else:
            _LOGGER.exception("Unexpected Xiaomi Cloud authentication failure")
        return "cloud_login_error"

    async def _async_resolve_cloud_device_id(self, host: str, token: str) -> str:
        """Same key the runtime coordinator uses, so the stored session is found after setup."""
        client = Mc1808Client(host, token)
        # ``device_id`` may do a blocking UDP handshake -> never in the event loop.
        return await self.hass.async_add_executor_job(client.cloud_device_id)  # type: ignore[attr-defined]

    async def _async_start_cloud_login(
        self,
        device_id: str,
        username: str,
        password: str,
        server: str,
        *,
        force: bool = True,
    ):
        """Start an interactive login.

        Returns ``(flow_result, error_key)``; both ``None`` means the login completed.
        """
        self._detach_cloud_client()
        self._captcha_challenge = None
        self._two_factor_challenge = None
        self._two_factor_resent = False
        client = XiaomiCloudClient(
            self.hass, device_id, username, password, server, in_flow=True  # type: ignore[attr-defined]
        )
        self._cloud_client = client
        try:
            await client.async_authenticate(force=force, interactive=True)
        except XiaomiCloudCaptchaRequired as exc:
            self._captcha_challenge = exc
            return await self.async_step_cloud_captcha(), None
        except XiaomiCloudTwoFactorRequired as exc:
            self._two_factor_challenge = exc
            return await self.async_step_cloud_two_factor(), None
        except Exception as err:  # noqa: BLE001
            return None, self._login_error_key(err)
        return None, None

    # ------------------------------------------------------------------- captcha

    async def async_step_cloud_captcha(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            client, challenge = self._cloud_client, self._captcha_challenge
            if client is None or challenge is None:
                return self.async_abort(reason="cloud_login_error")  # type: ignore[attr-defined]
            try:
                await client.async_continue_captcha(str(user_input[CONF_CAPTCHA_CODE]), challenge)
            except XiaomiCloudCaptchaRequired as exc:
                # Wrong code: Xiaomi issued a fresh image.
                self._captcha_challenge = exc
                errors[CONF_CAPTCHA_CODE] = "invalid_captcha"
            except XiaomiCloudTwoFactorRequired as exc:
                self._two_factor_challenge = exc
                return await self.async_step_cloud_two_factor()
            except Exception as err:  # noqa: BLE001
                errors["base"] = self._login_error_key(err)
            else:
                return await self._async_cloud_login_done()

        challenge = self._captcha_challenge
        placeholders = {"captcha_image": "", "captcha_mime": "image/jpeg"}
        if challenge is not None:
            placeholders = {
                "captcha_image": base64.b64encode(challenge.image_data).decode("ascii"),
                "captcha_mime": challenge.content_type,
            }
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="cloud_captcha",
            data_schema=vol.Schema({vol.Required(CONF_CAPTCHA_CODE): str}),
            errors=errors,
            description_placeholders=placeholders,
        )

    # ----------------------------------------------------------- e-mail code (2FA)

    async def async_step_cloud_two_factor(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            client, challenge = self._cloud_client, self._two_factor_challenge
            if client is None or challenge is None:
                return self.async_abort(reason="cloud_login_error")  # type: ignore[attr-defined]
            code = str(user_input.get(CONF_TWO_FACTOR_CODE) or "").strip()
            if user_input.get(CONF_RESEND_CODE):
                try:
                    await client.async_resend_two_factor(challenge)
                    self._two_factor_resent = True
                except Exception as err:  # noqa: BLE001
                    errors["base"] = self._login_error_key(err)
            elif not code:
                errors[CONF_TWO_FACTOR_CODE] = "invalid_two_factor"
            else:
                try:
                    await client.async_continue_two_factor(code, challenge)
                except XiaomiCloudInvalidTwoFactorCode:
                    errors["base"] = "invalid_two_factor"
                except Exception as err:  # noqa: BLE001
                    errors["base"] = self._login_error_key(err)
                else:
                    return await self._async_cloud_login_done()

        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="cloud_two_factor",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_TWO_FACTOR_CODE, default=""): str,
                    vol.Optional(CONF_RESEND_CODE, default=False): bool,
                }
            ),
            errors=errors,
            description_placeholders={
                "resent": "A new code was requested." if self._two_factor_resent else ""
            },
        )


class ConfigFlow(_CloudAuthFlowMixin, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2
    MINOR_VERSION = 3

    def __init__(self) -> None:
        self._user_input: dict[str, object] = {}
        self._reauth_entry: config_entries.ConfigEntry | None = None
        self._init_cloud_auth()

    # ------------------------------------------------------------- local device

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input:
            token = str(user_input.get(CONF_TOKEN, ""))
            if len(token) != 32 or any(c not in "0123456789abcdefABCDEF" for c in token):
                errors["base"] = "invalid_token"
            else:
                try:
                    client = Mc1808Client(str(user_input[CONF_HOST]), token)
                    info = await self.hass.async_add_executor_job(client.info)
                    if getattr(info, "model", None) != MODEL:
                        errors["base"] = "wrong_model"
                    else:
                        device_uid = await self.hass.async_add_executor_job(client.cloud_device_id)
                        await self.async_set_unique_id(f"{MODEL}:{device_uid}")
                        self._abort_if_unique_id_configured()
                        self._user_input = dict(user_input)
                        return await self.async_step_options()
                except AbortFlow:
                    raise
                except Exception:
                    errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_TOKEN): selector.TextSelector(selector.TextSelectorConfig(type="password")),
            }),
            errors=errors,
        )

    # ------------------------------------------------------------- cloud account

    async def async_step_options(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(self._user_input)
            data.update(user_input)
            data[CONF_POLL_INTERVAL] = _clean_poll_interval(data.get(CONF_POLL_INTERVAL))
            username = str(data.get(CONF_CLOUD_USERNAME, "")).strip()
            password = str(data.get(CONF_CLOUD_PASSWORD, ""))
            server = str(data.get(CONF_CLOUD_SERVER, "ru"))
            if not username or not password:
                errors["base"] = "cloud_credentials_required"
            else:
                try:
                    device_id = await self._async_resolve_cloud_device_id(
                        str(data[CONF_HOST]), str(data[CONF_TOKEN])
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    data[CONF_CLOUD_USERNAME] = username
                    self._pending_cloud_data = data
                    result, error = await self._async_start_cloud_login(
                        device_id, username, password, server
                    )
                    if result is not None:
                        return result
                    if error:
                        errors["base"] = error
                    else:
                        return await self._async_cloud_login_done()
        schema = self._cloud_schema(
            poll_interval=DEFAULT_POLL_INTERVAL,
            cloud_username="",
            cloud_password="",
            cloud_server="ru",
        )
        if user_input:
            # Keep what the user typed after an error (never echo the password back).
            suggested = {k: v for k, v in user_input.items() if k != CONF_CLOUD_PASSWORD}
            schema = self.add_suggested_values_to_schema(schema, suggested)
        return self.async_show_form(step_id="options", data_schema=schema, errors=errors)

    async def _async_cloud_login_done(self):
        if self._reauth_entry is not None:
            return self._async_finish_reauth()
        data = dict(self._pending_cloud_data)
        return self.async_create_entry(
            title=f"Dreame MC1808 ({data[CONF_HOST]})",
            data=data,
        )

    # ------------------------------------------------------------------- reauth

    async def async_step_reauth(self, entry_data):
        """Started by the coordinator when Xiaomi wants a captcha / e-mail code / new password."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if self._reauth_entry is None:
            return self.async_abort(reason="cloud_login_error")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._reauth_entry
        if entry is None:
            return self.async_abort(reason="cloud_login_error")
        errors: dict[str, str] = {}
        username_default = str(_entry_value(entry, CONF_CLOUD_USERNAME, ""))
        server_default = str(_entry_value(entry, CONF_CLOUD_SERVER, "ru"))
        if user_input is not None:
            username = str(user_input.get(CONF_CLOUD_USERNAME, "")).strip()
            password = str(user_input.get(CONF_CLOUD_PASSWORD, ""))
            server = str(user_input.get(CONF_CLOUD_SERVER, server_default))
            if not username or not password:
                errors["base"] = "cloud_credentials_required"
            else:
                try:
                    device_id = await self._async_resolve_cloud_device_id(
                        str(entry.data[CONF_HOST]), str(entry.data[CONF_TOKEN])
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    self._pending_cloud_data = {
                        CONF_CLOUD_USERNAME: username,
                        CONF_CLOUD_PASSWORD: password,
                        CONF_CLOUD_SERVER: server,
                    }
                    result, error = await self._async_start_cloud_login(
                        device_id, username, password, server
                    )
                    if result is not None:
                        return result
                    if error:
                        errors["base"] = error
                    else:
                        return await self._async_cloud_login_done()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_CLOUD_USERNAME, default=username_default): str,
                vol.Required(CONF_CLOUD_PASSWORD): _password_selector(),
                vol.Required(CONF_CLOUD_SERVER, default=server_default): _server_selector(),
            }),
            errors=errors,
            description_placeholders={"host": str(entry.data.get(CONF_HOST, ""))},
        )

    def _async_finish_reauth(self):
        entry = self._reauth_entry
        creds = self._pending_cloud_data
        new_data = {**entry.data, **{key: creds[key] for key in _CLOUD_KEYS}}
        new_options = {key: value for key, value in entry.options.items() if key not in _CLOUD_KEYS}
        changed = self.hass.config_entries.async_update_entry(entry, data=new_data, options=new_options)
        if not changed:
            # The update listener reloads on a change; reload explicitly otherwise.
            self.hass.async_create_task(self.hass.config_entries.async_reload(entry.entry_id))
        return self.async_abort(reason="reauth_successful")

    # ------------------------------------------------------------------- helpers

    @staticmethod
    def _cloud_schema(
        *,
        poll_interval: int,
        cloud_username: str,
        cloud_password: str,
        cloud_server: str,
    ) -> vol.Schema:
        schema: dict[Any, Any] = {
            vol.Required(CONF_CLOUD_USERNAME, default=cloud_username): str,
            vol.Required(CONF_CLOUD_PASSWORD, default=cloud_password): _password_selector(),
            vol.Required(CONF_CLOUD_SERVER, default=cloud_server): _server_selector(),
            vol.Required(CONF_POLL_INTERVAL, default=poll_interval): _poll_interval_selector(),
        }
        return vol.Schema(schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OptionsFlow(config_entry)


class OptionsFlow(_CloudAuthFlowMixin, config_entries.OptionsFlow):
    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self.entry = entry
        self._init_cloud_auth()

    async def async_step_init(self, user_input=None):
        errors: dict[str, str] = {}
        entry = self.entry
        if user_input is not None:
            data = dict(user_input)
            data[CONF_POLL_INTERVAL] = _clean_poll_interval(data.get(CONF_POLL_INTERVAL))
            username = str(data.get(CONF_CLOUD_USERNAME, "")).strip()
            password = str(data.get(CONF_CLOUD_PASSWORD, ""))
            server = str(data.get(CONF_CLOUD_SERVER, "ru"))
            if not username or not password:
                errors["base"] = "cloud_credentials_required"
            else:
                try:
                    device_id = await self._async_resolve_cloud_device_id(
                        str(entry.data[CONF_HOST]), str(entry.data[CONF_TOKEN])
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    data[CONF_CLOUD_USERNAME] = username
                    self._pending_cloud_data = data
                    # Only a changed account/password needs a fresh Xiaomi login (which may
                    # trigger captcha / e-mail code); otherwise the stored session is reused.
                    changed = (
                        username != str(_entry_value(entry, CONF_CLOUD_USERNAME))
                        or password != str(_entry_value(entry, CONF_CLOUD_PASSWORD))
                        or server != str(_entry_value(entry, CONF_CLOUD_SERVER, "ru"))
                    )
                    result, error = await self._async_start_cloud_login(
                        device_id, username, password, server, force=changed
                    )
                    if result is not None:
                        return result
                    if error:
                        errors["base"] = error
                    else:
                        return await self._async_cloud_login_done()

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_POLL_INTERVAL,
                    default=_clean_poll_interval(entry.options.get(CONF_POLL_INTERVAL, entry.data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))),
                ): _poll_interval_selector(),
                vol.Required(CONF_CLOUD_USERNAME, default=_entry_value(entry, CONF_CLOUD_USERNAME)): str,
                vol.Required(CONF_CLOUD_PASSWORD, default=_entry_value(entry, CONF_CLOUD_PASSWORD)): _password_selector(),
                vol.Required(CONF_CLOUD_SERVER, default=_entry_value(entry, CONF_CLOUD_SERVER, "ru")): _server_selector(),
            }),
            errors=errors,
        )

    async def _async_cloud_login_done(self):
        entry = self.entry
        creds = {key: self._pending_cloud_data[key] for key in _CLOUD_KEYS}
        poll = _clean_poll_interval(self._pending_cloud_data.get(CONF_POLL_INTERVAL))
        new_data = {**entry.data, **creds}
        new_options = {key: value for key, value in entry.options.items() if key not in _CLOUD_KEYS}
        new_options[CONF_POLL_INTERVAL] = poll
        self.hass.config_entries.async_update_entry(entry, data=new_data, options=new_options)
        return self.async_create_entry(title="", data=new_options)
