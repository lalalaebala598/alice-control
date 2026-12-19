from pathlib import Path
import re

VERSION = "0.9.0-beta.20"


def replace_once(path: str, pattern: str, replacement: str) -> None:
    file = Path(path)
    if not file.is_file():
        raise SystemExit(f"Required release file is missing: {path}")
    content = file.read_text(encoding="utf-8-sig")
    updated, count = re.subn(pattern, replacement, content, count=1)
    if count != 1:
        raise SystemExit(f"Expected exactly one version marker in {path}, found {count}")
    file.write_text(updated, encoding="utf-8-sig" if path.endswith(".cs") else "utf-8", newline="")
    if replacement not in file.read_text(encoding="utf-8-sig"):
        raise SystemExit(f"Version verification failed in {path}")


model = Path("models/glb/midi.glb")
if not model.is_file():
    raise SystemExit("Missing supplied Station Midi GLB.")
with model.open("rb") as stream:
    header = stream.read(12)
if len(header) != 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2 or int.from_bytes(header[8:12], "little") != model.stat().st_size:
    raise SystemExit("Station Midi GLB validation failed.")

replace_once("installer/Setup.cs", r"0\\.9\\.0 Beta 18|0\\.9\\.0 Beta 19", "0.9.0 Beta 20")
replace_once("installer/Setup.cs", r"0\\.9\\.0-beta\\.18|0\\.9\\.0-beta\\.19", VERSION)
replace_once("alice_control/updater.py", r'APP_VERSION = "0\\.9\\.0-beta\\.(?:18|19)"', f'APP_VERSION = "{VERSION}"')
replace_once("ui/app.js", r'"0\\.9\\.0-beta\\.(?:18|19)"', f'"{VERSION}"')
replace_once("main.py", r'AliceControl/0\\.9\\.0-beta\\.(?:18|19)', "AliceControl/0.9.0-beta.20")
print(f"Prepared Alice Control {VERSION}; supplied Station Midi GLB remains unchanged.")
