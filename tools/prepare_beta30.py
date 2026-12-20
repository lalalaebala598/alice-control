from hashlib import sha256
from pathlib import Path
import re

VERSION = "1.1.0"

model = Path("models/glb/midi.glb")
if not model.is_file():
    raise SystemExit("Missing supplied Station Midi GLB.")
before_hash = sha256(model.read_bytes()).hexdigest()
with model.open("rb") as stream:
    header = stream.read(12)
if len(header) != 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2 or int.from_bytes(header[8:12], "little") != model.stat().st_size:
    raise SystemExit("Station Midi GLB validation failed.")
if sha256(model.read_bytes()).hexdigest() != before_hash:
    raise SystemExit("Station Midi GLB changed during release preparation.")

updater = Path("alice_control/updater.py").read_text(encoding="utf-8")
installer = Path("installer/Setup.cs").read_text(encoding="utf-8-sig")
app = Path("ui/app.js").read_text(encoding="utf-8")
main = Path("main.py").read_text(encoding="utf-8")
if 'APP_VERSION = "1.1.0"' not in updater:
    raise SystemExit("Updater version is not 1.0.0.")
if "Alice Control · 1.1" not in installer:
    raise SystemExit("Installer branding is not set to version 1.0.")
if "БЕТА" in app or "0.9.0" in app or "0.9.0" in main:
    raise SystemExit("Legacy beta version text remains in the application.")
print(f"Prepared Alice Control {VERSION}; Station Midi GLB SHA-256 unchanged: {before_hash}.")
