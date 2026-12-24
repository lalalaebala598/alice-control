# Alice Control 3.0.44

## Smart Home layout and interaction polish

- Fixed the nested CSS grid that squeezed each room into one third of the available width.
- Room sections now use the full content width and device cards flow into a balanced responsive grid with consistent heights.
- Room filters are built from rooms that actually contain devices and duplicate room names are grouped into a single filter.
- Device toggles and range controls update optimistically without rebuilding the device list or moving the page.
- Removed the duplicate post-action refresh. Failed commands restore the previous control value; successful commands update the local state immediately.
- Scenario actions now show an in-place pending state and do not reload the dashboard.
