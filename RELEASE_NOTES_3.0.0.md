# Alice Control 3.0.0

Major release foundation.

- Unified player control row with the requested ordering: My Wave, dislike, previous, play/pause, next, like, lyrics.
- Added local application and artwork-cache size diagnostics in Settings.
- Added safe artwork-cache clearing without deleting profiles or credentials.
- Updated application and installer version metadata to 3.0.0.
- Retained QR sign-in visibility only while the Yandex account is not connected.
- Windows release pipeline runs Python and frontend tests, builds the installer, verifies SHA-256, and publishes the installer and checksum.

- Verified updates now start the installer automatically after download; the installer waits for the app to exit and launches the updated app when installation succeeds.
- Improved responsive metadata wrapping and headphone-output dropdown layering.
- Matched the mini-player seek thumb and hover feedback to the main player.
