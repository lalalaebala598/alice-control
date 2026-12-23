# Alice Control 3.0.14

## Artist profile click routing

- Artist cards are now registered in a WeakMap with their exact artist object.
- A document-level capture handler resolves card clicks before child handlers or other delegated listeners can cancel or swallow the event.
- The profile opens from the exact object associated with the clicked card, without a second lookup by display name.
- Added regression assertions for capture-phase routing, WeakMap identity, modal availability, and version consistency.

This release addresses the event-routing path specifically. It does not claim to validate the packaged WebView until the Windows build workflow completes.
