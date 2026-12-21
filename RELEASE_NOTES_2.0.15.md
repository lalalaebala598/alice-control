# Alice Control 2.0.15

## Adaptive layout and display optimization

- Reworked the desktop layout to adapt to available window width and height instead of relying on a fixed minimum page width.
- Compact-height layouts reduce spacing and player artwork size so the playback timeline, transport controls, output selector, and volume remain visible without unnecessary scrolling.
- Added responsive layout rules for narrower windows and small displays while preserving the desktop composition on larger monitors.
- Updated installer and updater version metadata to 2.0.15.

## Validation

- Python compile and unit tests.
- Frontend DOM, interaction, responsive-layout, and model tests.
- Windows installer build and SHA-256 verification.


## Listening history
- Fixed history recording when station metadata arrives in multiple state updates: incomplete track data no longer blocks later recording.
- History entries are marked as recorded only after the backend confirms a successful save; failed writes can be retried on the next station state update.
