from hashlib import sha256
from pathlib import Path
import re

VERSION = "0.9.0-beta.24"


def replace_once(path: str, pattern: str, replacement: str) -> None:
    file = Path(path)
    if not file.is_file():
        raise SystemExit(f"Required release file is missing: {path}")
    original = file.read_text(encoding="utf-8-sig")
    updated, count = re.subn(pattern, replacement, original, count=1)
    if count != 1:
        raise SystemExit(f"Expected one version marker in {path}, found {count}")
    file.write_text(updated, encoding="utf-8-sig" if path.endswith(".cs") else "utf-8", newline="")
    if replacement not in file.read_text(encoding="utf-8-sig"):
        raise SystemExit(f"Version verification failed in {path}")


model = Path("models/glb/midi.glb")
if not model.is_file():
    raise SystemExit("Missing supplied Station Midi GLB.")
before_hash = sha256(model.read_bytes()).hexdigest()
with model.open("rb") as stream:
    header = stream.read(12)
if (
    len(header) != 12
    or header[:4] != b"glTF"
    or int.from_bytes(header[4:8], "little") != 2
    or int.from_bytes(header[8:12], "little") != model.stat().st_size
):
    raise SystemExit("Station Midi GLB validation failed.")
if sha256(model.read_bytes()).hexdigest() != before_hash:
    raise SystemExit("Station Midi GLB changed during release preparation.")

replace_once("installer/Setup.cs", r"0\.9\.0 Beta 18", "0.9.0 Beta 24")
replace_once("installer/Setup.cs", r"0\.9\.0-beta\.18", VERSION)
replace_once("alice_control/updater.py", r'APP_VERSION = "0\.9\.0-beta\.18"', f'APP_VERSION = "{VERSION}"')
replace_once("ui/app.js", r'"0\.9\.0-beta\.18"', f'"{VERSION}"')
replace_once("main.py", r'AliceControl/0\.9\.0-beta\.18', "AliceControl/0.9.0-beta.24")

print(f"Prepared Alice Control {VERSION}; Station Midi GLB SHA-256 unchanged: {before_hash}.")
