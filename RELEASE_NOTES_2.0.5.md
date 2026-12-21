# Alice Control 2.0.5

## Karaoke Mode

- Add a full-screen karaoke experience with album-art ambience, responsive lyric typography, animated line transitions, and playback controls.
- Fetch lyrics from the authenticated Yandex Music catalog first using its LRC endpoint.
- Fall back to LRCLIB when Yandex does not provide lyrics for a track.
- Parse LRC timestamps, synchronize the active line with station or PC playback, and allow seeking by selecting a lyric line.
- Display plain lyrics when timed lyrics are unavailable, without inventing timestamps.
- Ignore stale lyric responses after the playing track changes.
- Respect the application's reduced-motion preference.

## Compatibility

- Works with playback on a Yandex Station and with audio transferred to the computer.
- No additional Python package is required.
