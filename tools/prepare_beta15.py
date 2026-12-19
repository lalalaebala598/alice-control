from pathlib import Path
import re

VERSION = "0.9.0-beta.15"

def replace_version(path: str, pattern: str, replacement: str) -> None:
    file = Path(path)
    if not file.is_file():
        raise SystemExit(f"Required release file is missing: {path}")
    content = file.read_text(encoding="utf-8-sig")
    updated, count = re.subn(pattern, replacement, content, count=1)
    if count != 1:
        if replacement in content:
            return
        raise SystemExit(f"Could not update version in {path}")
    file.write_text(updated, encoding="utf-8-sig" if path.endswith(".cs") else "utf-8", newline="")

# Beta 15 ships the user-supplied GLB unchanged. Do not edit or rebuild its geometry/materials here.
model = Path("models/glb/midi.glb")
if not model.is_file():
    raise SystemExit("Missing user-supplied Station Midi model: models/glb/midi.glb")
with model.open("rb") as stream:
    header = stream.read(12)
if len(header) != 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
    raise SystemExit("Station Midi model is not a valid GLB 2.0 file.")
declared_length = int.from_bytes(header[8:12], "little")
if declared_length != model.stat().st_size:
    raise SystemExit("Station Midi GLB length does not match its header.")

replace_version("installer/Setup.cs", r"0\.9\.0 Beta 6", "0.9.0 Beta 15")
replace_version("installer/Setup.cs", r"0\.9\.0-beta\.6", VERSION)
replace_version("alice_control/updater.py", r'APP_VERSION = "0\.9\.0-beta\.6"', f'APP_VERSION = "{VERSION}"')
replace_version("ui/app.js", r'"0\.9\.0-beta\.6"', f'"{VERSION}"')
print(f"Prepared Alice Control {VERSION}; Station Midi GLB kept byte-for-byte unchanged.")
