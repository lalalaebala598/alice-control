# Alice Control 0.9.0 Beta 6

## Playback and synchronization
- Refresh station state every 2.5 seconds while the app is visible.
- After play, pause, next, previous, or seek, request multiple follow-up snapshots so a stale acknowledgement is less likely to leave the interface out of date.
- Recognize additional Glagol playback-state representations, including string-valued `playerState` / `playbackState` fields.
- Keep command acknowledgements separate from confirmed station state.

## Rendering stability
- Reduce default 3D preview rendering from 60 FPS to 30 FPS, with 24 FPS economy and 45 FPS high-quality modes.
- Reduce default canvas pixel ratio to limit GPU load on integrated graphics.
- Set explicit WebGL context options and retain graceful fallback when a performance caveat is reported.

## Updates
- Application and installer display version: 0.9.0 Beta 6.
- GitHub release lookup supports the public Atom feed when the REST API is rate-limited or omits an asset digest.
- Downloaded installers still require a validated SHA-256 checksum before installation.

## Validation performed
- Python unit tests: 19 passed.
- Frontend tests: 9 passed.
- GLB catalog/model tests: 5 passed.
- JavaScript syntax check: passed.
- Python compile check: passed.

## Device-specific validation still required
- Confirm transport command behavior against the exact Yandex Station Midi firmware.
- Confirm real track metadata and cover payloads from the user's station.
- Confirm visual stability on the target Windows/WebView graphics driver.
- Validate installer upgrade behavior on Windows before publishing a release.
