# Alice Control 3.0.13

## Critical fix: artist cards open their profile

- Removed the conflicting delegated click branch for `.artist-card`. It called `stopImmediatePropagation()` before resolving the artist by name, which could swallow the card's own handler when lookup failed.
- Artist cards now use their own click listener and pass the exact artist object to `openArtistProfile`, avoiding a fragile second lookup by display name.
- Explicitly keep artist buttons enabled.
- Added a regression test that prevents the delegated handler from intercepting artist cards and verifies the direct handler.
