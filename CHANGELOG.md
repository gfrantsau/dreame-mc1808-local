# Changelog

All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/).

## [0.9.1]
### Added
- Crops the native MC1808 map image to the actual rendered map bounds.
- Publishes calibration points with the native map image for precise room, robot and charger overlays.
- Invalidates pre-crop cached maps so the new image format is generated automatically.

### Changed
- Bumped the integration version to **0.9.1**.

## [0.9.0]
### Added
- Added dedicated **Controls** for room cleaning: Room IDs, Room repeats and Clean rooms.
- Added dedicated **Controls** for rectangular zone cleaning: Zone coordinates, Zone repeats and Clean zone.
- Added persistent UI input restoration for room/zone parameters after Home Assistant restarts.
- Added diagnostic map entities for source, errors, last update and room count.

### Changed
- Clarified the entity layout into **Controls**, **Sensors**, **Configuration** and **Diagnostic**.
- Corrected documentation: `clean_rooms` / `clean_zone` are vacuum entity services (`vacuum.clean_rooms` / `vacuum.clean_zone`), not `dreame_mc1808.*` domain services.


## [0.8.0]
### Changed
- **Polling interval** is now a number box with a unit (seconds) and an explanation, instead of an unlabeled slider.
  Values are validated (5-120 s) and stored as whole numbers.
### Added
- GitHub/HACS packaging: `hacs.json`, CI (tests, hassfest, HACS validation), release workflow, issue templates,
  English and Russian documentation, MIT license.
- Package-consistency tests (manifest/version/translations/services).

## [0.7.9]
### Removed
- The Xiaomi Cloud Map Extractor fallback: the *Live map image* setting, the unused `camera` module and every
  lookup of foreign image entities. The integration is fully standalone. Old `map_source` values in existing
  config entries are ignored.

## [0.7.8]
### Fixed
- Endless re-authentication loop after entering the e-mail code. Xiaomi sends a `userId` cookie with `Max-Age=0`
  (a deletion marker); it was taken for the session lifetime, so every new session looked expired at once.
  Zero / too-short values are ignored now (default lifetime 20 days).

## [0.7.7]
### Added
- Diagnostics: the log tells why a stored session was not reused and why the Xiaomi API rejected a session.
### Changed
- A generic API code `-1` no longer forces a password re-login.

## [0.7.6]
### Fixed
- E-mail step failed with "did not establish identity_session" when Xiaomi scoped that cookie to another
  path/domain: the cookie is now looked up in the whole jar and captured from `Set-Cookie`.

## [0.7.5]
### Added
- Reworked Xiaomi Cloud login (password -> captcha -> e-mail code), following Xiaomi Cloud Map Extractor
  v3.0.0-alpha-24: dedicated session per login, persisted device identity, Home Assistant **Re-authenticate**
  flow, captcha image refresh and MIME detection, retryable e-mail code with *Send a new code*, precise error
  messages, Russian translation.
### Fixed
- Background map polling could request an e-mail code on every poll (every 60 s) once the session expired. Background
  logins never trigger captcha / e-mail challenges any more; Home Assistant asks for re-authentication instead.
- Captcha and e-mail steps were missing in the *options* translations (the captcha image was invisible there).
- The stored session was keyed with a device id read in the event loop (blocking UDP handshake) and could differ
  from the one used at runtime.
- API 401/403 caused unbounded re-login recursion; now at most one forced re-login with a 5-minute cool-down.

[0.9.0]: https://github.com/gfrantsau/dreame-mc1808-local/releases/tag/v0.9.0
[0.8.0]: https://github.com/gfrantsau/dreame-mc1808-local/releases/tag/v0.8.0
