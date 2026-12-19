from pathlib import Path
import re

VERSION = "0.9.0-beta.17"


def update_or_verify(path: str, pattern: str, replacement: str) -> None:
    file = Path(path)
    if not file.is_file():
        raise SystemExit(f"Required release file is missing: {path}")
    content = file.read_text(encoding="utf-8-sig")
    updated, count = re.subn(pattern, replacement, content, count=1)
    if count == 0 and replacement not in content:
        raise SystemExit(f"Could not synchronize Beta 17 version in {path}")
    file.write_text(
        updated,
        encoding="utf-8-sig" if path.endswith(".cs") else "utf-8",
        newline="",
    )
    verified = file.read_text(encoding="utf-8-sig")
    if replacement not in verified:
        raise SystemExit(f"Beta 17 version verification failed in {path}")


# Keep the user-supplied Station Midi model byte-for-byte unchanged.
model = Path("models/glb/midi.glb")
if not model.is_file():
    raise SystemExit("Missing user-supplied Station Midi model: models/glb/midi.glb")
with model.open("rb") as stream:
    header = stream.read(12)
if len(header) != 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
    raise SystemExit("Station Midi model is not a valid GLB 2.0 file.")
if int.from_bytes(header[8:12], "little") != model.stat().st_size:
    raise SystemExit("Station Midi GLB length does not match its header.")

update_or_verify(
    "installer/Setup.cs",
    r"0\\.9\\.0 Beta 16",
    "0.9.0 Beta 17",
)
update_or_verify(
    "installer/Setup.cs",
    r"0\\.9\\.0-beta\\.16",
    VERSION,
)
update_or_verify(
    "alice_control/updater.py",
    r'APP_VERSION = "0\\.9\\.0-beta\\.16"',
    f'APP_VERSION = "{VERSION}"',
)
update_or_verify(
    "ui/app.js",
    r'"0\\.9\\.0-beta\\.16"',
    f'"{VERSION}"',
)
update_or_verify(
    "main.py",
    r'AliceControl/0\\.9\\.0-beta\\.16',
    "AliceControl/0.9.0-beta.17",
)

print(f"Prepared Alice Control {VERSION}; Station Midi GLB kept byte-for-byte unchanged.")
