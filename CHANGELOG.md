# Changelog

## [0.9.32]
### Fixed
- Use config-entry-scoped device-registry lookups on supported Home Assistant versions while preserving compatibility with older supported releases.
- Added regression coverage for the scoped lookup and legacy fallback.

## [0.9.31]
### Fixed
- Post-docking grace refreshes now replace the HA map image with the freshly requested raster while continuing to update robot coordinates.
- Added regression coverage for full map refreshes during the 30-second Docked grace period.


## [0.9.30]
### Fixed
- Keep requesting fresh map frames and robot coordinates for 30 seconds after the vacuum enters Docked.
- Docked grace probes update the robot position without replacing the stable rendered room map with a transient docked raster.
- Added regression coverage for the 30-second post-docking probe window.


## [0.9.29]
### Fixed
- Removed the last stale call to the deleted movement-trail session API from the standard `vacuum.start` path.
- Added regression coverage so standard starts remain independent from the removed trail lifecycle.
- Standard `vacuum.start` now runs without any movement-trail session dependency.


## [0.9.28]
### Removed
- Removed the unused canonical movement trail and movement-trail session from the integration, including persistent cache storage, lifecycle tracking, and map-image attributes.
- Xiaomi raster-path remains the sole map trail representation.


## [0.9.27]
### Fixed
- Stop replacing the stable map when the vacuum reaches the dock; the automatic post-docking raster refresh is removed.
- The last stable map remains visible through the docked transition and can still be updated by an explicit map refresh or the next cleaning session.
- Added regression coverage to ensure docking does not trigger a final map refresh.


## [0.9.26]
### Fixed
- Continue updating only the robot position while returning to the dock, without replacing the stable raster map with intermediate frames.
- Added regression coverage for live position tracking during return-to-dock.


## [0.9.25]
### Fixed
- Stop automatic fresh-map polling while the MC1808 is returning to the dock, preventing incomplete intermediate map frames from replacing the last stable map.
- Delay the final post-docking fresh-map request by 8 seconds and persist the settled result as the new stable map.
- Added regression coverage for the returning-state map refresh path.


## [0.9.24]
### Fixed
- Handle the MC1808 remote-control response error `byte indices must be integers or slices, not str` from python-miio without treating the movement command as failed.
- Added regression coverage for the malformed remote-control response.
- Made release automation safe when duplicate release workflow runs occur after a temporary release branch has already been deleted.


## [0.9.23]
### Fixed
- Persist the last robot position in raster/map coordinates alongside the vacuum coordinate.
- Expose the persistent map-space position on the map image entity so Lovelace cards can restore an idle marker without re-fitting a vacuum-to-map transform after reload.
- Add regression coverage for map-space persistence and calibration changes.

## [0.9.22]
### Fixed
- Persist the last valid robot position in Home Assistant storage so it remains available across map refreshes, restarts, and different clients.
- Expose the persisted position and its timestamp on the map image entity for cross-device card rendering.

## [0.9.21]
### Fixed
- Prevent the known `python-miio 0.5.12` response-decoding `UnboundLocalError` from breaking MC1808 remote-control actions.
- Keep the exception propagation unchanged for non-remote-control actions.
- Added regression coverage for malformed remote-control responses.

## [0.9.14]
### Fixed
- Fixed the Regenerate map button icon so Home Assistant displays the explicit map-path action icon.

## [0.9.13]
### Fixed
- Map refresh now uses the fresh cloud object name returned by the MC1808, so a map deleted in Xiaomi Home can be fetched again after the robot creates a new map object.
- Added a dedicated **Regenerate map** control that starts MC1808 Fast Mapping (mode 21) and keeps it separate from movement-trail cleaning sessions.


## [0.9.12]
### Fixed
- Battery is refreshed in the dedicated 3-second local status poll instead of waiting for the normal coordinator interval.
- Removed the Voice package text control from Configuration.
- Removed the duplicate Warning code diagnostic and cleans up old registry entries for both removed entities.
- Restored an explicit Room IDs icon.

## [0.9.11]
### Fixed
- Live movement trail now requests a fresh MC1808 map frame on every 3-second live-map cycle, preventing position samples and cleaning movements from being skipped.

## [0.9.10]
### Fixed
- Release automation now runs only from the release-branch creation event, eliminating the race between concurrent create/push workflows that could leave a red duplicate release run.

## [0.9.9]
### Fixed
- Live map polling now downloads the latest available cloud map every 3 seconds while requesting a fresh vacuum map frame only every 9 seconds, avoiding a slow frame request on every position update.
- Fast movement frames no longer rewrite the full map cache on every poll; movement-trail persistence is throttled and still flushed when the session finishes.
- The charging-station coordinate is latched from the first valid map frame and reused across later frames, preventing dock-marker jitter.

## [0.9.8]
### Fixed
- Movement-trail recording now starts only after the current cleaning task has real progress, so travel to a selected room/zone is not added to the trail.
- Returning to the dock no longer records new trail points.
- Finished trails end at the last position recorded during actual cleaning and are never extended to the dock.

## [0.9.7]
### Changed
- Rebuilt movement-trail session handling around one canonical integration-owned trail.
- The map image entity now publishes trail updates directly through coordinator state, so all connected Lovelace clients receive route changes without a page refresh.
- A session starts with the robot's actual current map position when available; the trail is cleared only when a genuinely new cleaning session starts.
- Pause/resume and returning-to-dock keep the same trail; finishing a session stops recording but keeps the route until the next session.
- The charging-station coordinate is never injected into the movement trail as a synthetic endpoint.

## [0.9.6]
### Added
- Persistent movement trail stored by the integration and exposed through the map image entity so every Lovelace client sees the same route.
- The trail covers movement from the dock to the selected area, the cleaning path, and the return to the dock.
- A new cleaning session clears the previous trail; pause/resume preserves it.

## [0.9.5]
### Fixed
- Added a dedicated 3-second status/charging poll while the robot is cleaning or returning.
- When MC1808 reports charging locally, the integration now exposes Docked/Charging even if the status property temporarily remains at Returning.
- Status and charging state are refreshed independently from the cloud map refresh.

## [0.9.4]
### Fixed
- Live map refresh now explicitly requests a fresh MC1808 map I-frame from the vacuum before downloading the cloud map.
- The integration uses the object name returned by the vacuum's map request, keeping the robot position and cleaning path from the same fresh map frame.
- The live map refresh keeps the MC1808-specific 3-second interval while moving.


## [0.9.3]
### Fixed
- Live map refresh while the robot is cleaning/returning is now performed every 3 seconds instead of every 10 seconds, allowing the card to track robot movement and freshly cleaned path data with low latency.


All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/).

## [0.9.2]
### Fixed
- Room/zone clean buttons crashed (called missing coordinator methods); cleaning commands are centralized on the coordinator.
- Zone cleaning uses the verified flat mc1808 payload; pause uses 3.2 stop-sweeping and Stop uses 18.2 stop-clean; status 4 maps to paused.
- clean_area reads 18.3 size and is coerced to a number; cumulative sensors are TOTAL_INCREASING.
- Coordinator batches property reads, shuts down cleanly and detaches the cloud session; map image uses the CoordinatorEntity lifecycle; map refresh no longer blocks the service call.
- Diagnostics guard empty data; removed single_config_entry; removed dead service schemas.
### Changed
- Credentials are stored only in entry.data (options hold the polling interval); existing entries are migrated.
- Entity/device identity is keyed by the stable miio did instead of the IP; registries are migrated in place.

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
