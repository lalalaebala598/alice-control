# Alice Control 5.4.1

## Artist photo fix
- Fixed artist portraits in the library cards: asynchronous image responses were rejected because the expected photo URL was not stamped on the card image.
- Artist profile hydration now uses the same guarded portrait-loading pipeline as the profile gallery.
- Added a regression test for the card/profile image handoff.

This is a focused hotfix on top of 5.4.0.
