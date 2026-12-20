# Alice Control 1.2.0

## Music experience
- Reworked the Music page with a clearer now-playing layout, improved hierarchy, responsive controls and a refreshed library.
- Added local search across saved liked tracks and albums.
- Added collection counts for liked tracks and saved albums.
- Improved library synchronization feedback and prevented overlapping sync requests.
- Library responses are discarded if the connected Yandex account changes while synchronization is running.
- Saved track and album playback continues to require confirmation from the selected Station before success is reported.

## Playback and volume
- Refined the floating mini-player and equalizer-style volume controls.
- Increased the visual volume meter to 36 bars.
- Reduced slider debounce and coalesced rapid backend volume updates so the latest requested value is not silently dropped.
- Refresh animations remain short click acknowledgements rather than indefinite request spinners.

## Yandex ID
- Fixed QR session exchange to rely on the Passport session cookies set by `get_session`, rather than assuming that endpoint returns a stable JSON body.
- Tightened QR login validation: session confirmation, session cookies, OAuth token and Yandex Music client initialization are checked before the token is saved.
- Corrected the connected-status wording so the frontend recognizes a successful login.
- Added protection against stale session-validation workers overwriting a newer login or logout.
- Distinguish rejected/expired credentials from temporary network failures.

## Verification
- The Windows CI workflow runs the Python unit suite, frontend contract tests, model checks, artwork catalog validation and installer build.
- A successful CI run does not replace testing QR login and playback against a real Yandex account and physical Station. Those require a local Windows device and must be confirmed before calling hardware integration fully verified.
