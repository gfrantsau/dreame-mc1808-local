# Dreame MC1808 Local

[![Tests](https://github.com/gfrantsau/dreame-mc1808-local/actions/workflows/tests.yml/badge.svg)](https://github.com/gfrantsau/dreame-mc1808-local/actions/workflows/tests.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Home Assistant integration for the **Xiaomi Mi Robot Vacuum-Mop 1C** (`dreame.vacuum.mc1808`).
Robot control and status run **locally over your LAN**; the room map is fetched directly from Xiaomi Cloud and
rendered locally. No other map integration is needed.

*Русская версия: [README.ru.md](README.ru.md)*

## Features

- Start / pause / stop / return to base / locate, fan speed, water level, cleaning mode.
- Whole-house, **room** and **rectangular zone** cleaning. Room and zone cleaning have dedicated controls in the device UI; the underlying entity services are `vacuum.clean_rooms` and `vacuum.clean_zone`.
- Native `image` entity with the room map plus room list, charger and robot position as attributes.
  The last map is cached, so a Xiaomi outage does not blank the map.
- Sensors for battery, cleaning statistics, consumables (brushes, filter), faults.
- Do-not-disturb schedule, volume, voice package, remote control, save-map mode, and map regeneration.
- Robust Xiaomi login: password, **captcha** and **e-mail code**, with a Home Assistant *Re-authenticate* flow.

## Requirements

- Home Assistant **2024.12** or newer.
- The robot's **IP address** and its 32-character **local token**
  (e.g. via [Xiaomi Cloud Tokens Extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor)).
- A **Xiaomi account** that owns the robot. The MC1808 does not return the full map over the local API; it is
  delivered as a cloud object, so the account is used *only* for the map.

## Installation

### HACS (recommended)
1. HACS → ⋮ → **Custom repositories** → add `https://github.com/gfrantsau/dreame-mc1808-local`, category **Integration**.
2. Install **Dreame MC1808 Local**, restart Home Assistant.

### Manual
Copy `custom_components/dreame_mc1808` into your Home Assistant `config/custom_components/` folder
(or unpack `dreame_mc1808.zip` from the latest release there) and restart.

## Configuration

*Settings → Devices & services → Add integration → Dreame MC1808 Local*

1. **Robot** - IP address and local token. The model is verified.
2. **Xiaomi account** - account, password, region (`ru`, `de`, `us`, `sg`, `tw`, `in`, `i2`, `cn`; pick the one your
   robot is registered in) and the **status polling interval**.
3. Depending on what Xiaomi asks for: a **captcha** (type the characters from the picture) and/or the
   **verification code Xiaomi e-mails to your account**.

Xiaomi decides whether it wants a captcha or an e-mail code (usually for a new device/IP), so you may see either,
both, or neither.

### Options

| Option | Meaning |
| --- | --- |
| Status polling interval | How often robot status is read over the LAN: 5-120 s, default 10 s. Lower = faster updates, more network/robot load. The map is refreshed every 3 seconds while cleaning, returning, fast mapping, or manual remote control, plus on activity transitions and via the *Refresh map* button. No idle minute-by-minute cloud map polling is performed. |
| Xiaomi account / password / region | Changing them triggers a new Xiaomi login (captcha / e-mail code may be requested). Changing only the polling interval does not. |

## How the Xiaomi login behaves

- The session is stored by Home Assistant and normally lasts about 20 days.
- When Xiaomi stops accepting it, the integration does **not** retry in the background (that would e-mail you a code
  on every poll). Home Assistant shows a **Re-authenticate** notification instead; log in once and the map resumes.
- Wrong captcha → a new picture is shown. Wrong e-mail code → enter it again, or tick **Send a new code** and submit
  with an empty code field.
- Only **e-mail** verification is supported. If Xiaomi offers only SMS, confirm the login once in the Mi Home app
  on the same network and try again. QR-code login is not implemented.

## Device UI and entities

The device page is intentionally split into four Home Assistant groups:

- **Controls** - vacuum control, cleaning mode, water level, volume, DND, save-map mode, locate/return/stop,
  maintenance buttons, map refresh, plus room and zone cleaning.
- **Sensors** - battery, charging/state information, cleaning progress and statistics, and consumable life.
- **Configuration** - DND start/stop time, voice package and the raw cleaning schedule.
- **Diagnostic** - fault/warning codes, task completion, timezone and map diagnostics.

Room cleaning uses three Controls entities: **Room IDs**, **Room repeats** and **Clean rooms**. Enter IDs as `1,2,3`
in the order the robot should clean them. The Room IDs entity exposes `available_room_ids` from the current map.

Zone cleaning uses **Zone coordinates**, **Zone repeats** and **Clean zone**. Enter coordinates as `x1,y1,x2,y2`.
The repeat values are restored by Home Assistant after a restart.

The map remains a dedicated `image` entity and exposes the current rooms, room count, robot position, charger and map
fetch status as attributes/diagnostics.

### Services

The advanced API is kept as entity services on the vacuum entity. In Developer Tools → Actions use `vacuum.clean_rooms`,
`vacuum.clean_zone`, `vacuum.update_map`, `vacuum.set_dnd`, `vacuum.play_sound`, `vacuum.set_voice`,
`vacuum.remote_control_start`, `vacuum.remote_control_move`, `vacuum.remote_control_stop` and `vacuum.remote_control_exit`.
Room IDs for `vacuum.clean_rooms` are also available in the map entity's `rooms` attribute.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Map entity is *unavailable* | The first map is fetched during integration startup when no cached map is available. If it remains unavailable, check the `map_error` attribute. |
| "Xiaomi Cloud rejected the account or password" | Check account/password and that the **region** matches where the robot is registered. |
| "Xiaomi refused to send the verification e-mail" | Wait a few minutes (rate limit) and retry. |
| "...unsupported verification method" | Xiaomi offered SMS only; confirm the login in the Mi Home app first. |
| Re-authenticate notification appears | Expected when the session expired; log in once. |

Enable debug logging and attach the relevant lines to an issue (they never contain passwords, tokens or codes):

```yaml
logger:
  logs:
    custom_components.dreame_mc1808: debug
```

## Privacy and security

- Account name and password are stored in the Home Assistant config entry (as for most cloud integrations); the
  Xiaomi session and the map cache live in Home Assistant's `.storage`. Protect your backups accordingly.
- Passwords, tokens, captcha content and verification codes are never logged.
- Local control never leaves your network; Xiaomi Cloud is contacted only for login and map download.

## Credits and disclaimer

The login flow follows the approach of [Xiaomi Cloud Map Extractor](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Xiaomi-Cloud-Map-Extractor)
(MIT, Piotr Machowski). Map parsing uses [`vacuum-map-parser-dreame`](https://pypi.org/project/vacuum-map-parser-dreame/),
device access uses [`python-miio`](https://github.com/rytilahti/python-miio).
This project is not affiliated with Xiaomi, Dreame or Home Assistant.

## License

[MIT](LICENSE)
