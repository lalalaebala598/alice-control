# Alice Control 3.0.41

## Artist profiles: catalog reliability and visual redesign

- Added catalog fallbacks for artist discography and popular tracks, including track-ID hydration when the primary artist-track endpoint returns no items.
- Artist metadata enrichment now tries additional artist detail endpoints when biography or genres are missing.
- Artist profile sections report an honest partial/empty state instead of looking permanently stuck.
- Enlarged artist portraits substantially and redesigned the profile layout with a wider dialog, calmer spacing, clearer hierarchy, and more generous release cards.
- Preserved independent section loading so one unavailable catalog endpoint does not hide the rest of the profile.
