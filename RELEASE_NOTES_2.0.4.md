# Alice Control 2.0.4

## Yandex Music feedback synchronization

- Resolve the exact catalog track using its title, artist, and album instead of trusting a generic numeric player ID supplied by station firmware.
- Send like and dislike changes to the explicitly identified authenticated Yandex account.
- Read the liked and disliked collections back from Yandex after each mutation.
- Confirm success only after the server-side library reflects the requested state.
- Retry briefly while Yandex propagates the change and show an error instead of silently keeping an optimistic local state when confirmation fails.

## Interface and compatibility

- Pass album metadata through the feedback action pipeline.
- Preserve the existing optimistic interface and serialized action queue.
- Update the application and Windows installer version to 2.0.4.
