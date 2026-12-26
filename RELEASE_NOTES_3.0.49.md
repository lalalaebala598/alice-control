# Alice Control 3.0.49

## Faster listening history artwork

- History cover lookups now start only when an item approaches the viewport instead of launching a lookup for every history row at once.
- Cover requests are limited to four concurrent lookups to avoid thread/network bursts and keep the interface responsive.
- Identical tracks share one in-flight artwork request and all visible instances receive the same result.
- Successfully resolved covers are cached in the UI for instant reuse during the current session, with a bounded 300-entry cache.
- A 320px prefetch margin keeps nearby covers ready before the user scrolls to them.
- Preserves the existing verified disk cache, artwork validation, and lazy image decoding.
