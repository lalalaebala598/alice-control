# Alice Control 5.5.0

## Artist catalog rebuild
- Rebuilt artist catalog loading around Yandex Music's paginated `artists_tracks` endpoint.
- Fetch every primary artist track page instead of treating the first page as the full catalog.
- Fetch complete direct discography and collaborative release pages using API pagination metadata.
- Load tracks from collaborative releases into a dedicated guest-appearance section.
- Select the newest release across direct and collaborative releases for the profile spotlight.
- Normalize list-shaped and model-shaped API responses and nested track records.
- Expose partial catalog failures clearly instead of presenting an empty catalog as successfully loaded.
- Added regression tests for pagination, nested tracks, collaborations, and newest release selection.
