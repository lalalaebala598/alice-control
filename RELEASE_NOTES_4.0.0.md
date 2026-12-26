# Alice Control 4.0.0

## Major update

### Headphone playback
- Persist the local headphone volume between sessions and output switches.
- Initialise the headphone volume from the saved preference, falling back to the station's reported level instead of Qt's default 100%.
- Apply headphone slider changes immediately at 1% resolution. Station volume retains its 5% UI increments.

### Library and history
- Add a dedicated liked Albums collection.
- Rename the negative-feedback section to «Дизлайк».
- Keep track IDs and station-provided artwork URLs in listening history.
- Migrate the previous history file safely without deleting the original data.

### Stations and interface
- Add a persistent default station selector.
- Keep the left navigation pinned while scrolling.
- Remove redundant version text from the sidebar and the network scan row from Settings.
- Collapse seasonal options until the winter theme is enabled.
- Display update notifications in a fixed, animated top layer.
- Add smoother artist-profile transitions and smart-home visual refinements.

The release preserves existing account credentials and local application data.
