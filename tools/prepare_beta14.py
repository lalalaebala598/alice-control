from pathlib import Path

def replace_once(path, old, new):
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if old not in text:
        if new in text:
            return
        raise SystemExit(f"Expected source text not found in {path}: {old[:70]}")
    p.write_text(text.replace(old, new, 1), encoding="utf-8-sig" if path.endswith(".cs") else "utf-8", newline="")

setup = "installer/Setup.cs"
replace_once(setup, 'Label eyebrow = MakeLabel("УСТАНОВКА ПРИЛОЖЕНИЯ", 29, 94, 280, 17, 8F, Color.FromArgb(163, 139, 184), true);',
             'Label eyebrow = MakeLabel(updateMode ? "БЕЗОПАСНОЕ ОБНОВЛЕНИЕ" : "УСТАНОВКА ПРИЛОЖЕНИЯ", 29, 94, 280, 17, 8F, Color.FromArgb(163, 139, 184), true);')
replace_once(setup, 'Controls.Add(destinationTitle);\n            installPathLabel =', 'Controls.Add(destinationTitle);\n            destinationTitle.Visible = !updateMode;\n            installPathLabel =')
replace_once(setup, 'installPathLabel.AutoEllipsis = true;\n            Controls.Add(installPathLabel);', 'installPathLabel.AutoEllipsis = true;\n            Controls.Add(installPathLabel);\n            installPathLabel.Visible = !updateMode;')
replace_once(setup, 'browseButton.Enabled = !updateMode;\n            Controls.Add(browseButton);', 'browseButton.Enabled = !updateMode;\n            browseButton.Visible = !updateMode;\n            Controls.Add(browseButton);')
replace_once(setup, 'Controls.Add(desktopShortcut);\n\n            status = MakeLabel("Готово к установке", 29, 386, 320, 17, 8.5F, Muted, false);',
             'desktopShortcut.Visible = !updateMode;\n            Controls.Add(desktopShortcut);\n\n            status = MakeLabel(updateMode ? "Приложение обновится на месте. Настройки сохранятся." : "Готово к установке", 29, updateMode ? 321 : 386, updateMode ? 340 : 320, 17, 8.5F, Muted, false);')
replace_once(setup, 'progressLabel = MakeLabel("", 380, 386, 212, 17, 8F, Muted, false);', 'progressLabel = MakeLabel("", 380, updateMode ? 321 : 386, 212, 17, 8F, Muted, false);')
replace_once(setup, 'progress.SetBounds(29, 407, 562, 4);', 'progress.SetBounds(29, updateMode ? 352 : 407, 562, 4);')
replace_once(setup, 'Alice Control · 0.9.0 Beta 6', 'Alice Control · 0.9.0 Beta 14')
replace_once(setup, '0.9.0-beta.6', '0.9.0-beta.14')
replace_once("alice_control/updater.py", 'APP_VERSION = "0.9.0-beta.6"', 'APP_VERSION = "0.9.0-beta.14"')
replace_once("ui/app.js", '"0.9.0-beta.6"', '"0.9.0-beta.14"')

# Add the five real fabric finishes to the Station Midi GLB at build time.
# This keeps the original detailed geometry and textures while adding material variants.
import copy
import json
import re
import struct

model_path = Path("models/glb/midi.glb")
if not model_path.is_file():
    raise SystemExit(f"Station Midi model not found: {model_path}")

raw = model_path.read_bytes()
if len(raw) < 20 or raw[:4] != b"glTF":
    raise SystemExit("Station Midi GLB has an invalid header.")

chunks = []
offset = 12
json_index = None
while offset + 8 <= len(raw):
    chunk_length, chunk_type = struct.unpack_from("<II", raw, offset)
    start = offset + 8
    end = start + chunk_length
    if end > len(raw):
        raise SystemExit("Station Midi GLB contains a truncated chunk.")
    chunks.append((chunk_type, raw[start:end]))
    if chunk_type == 0x4E4F534A:
        json_index = len(chunks) - 1
    offset = end

if json_index is None:
    raise SystemExit("Station Midi GLB has no JSON chunk.")

document = json.loads(chunks[json_index][1].decode("utf-8").rstrip(" \\0"))
materials = document.setdefault("materials", [])
suffixes = {
    "black": [0.0091340587, 0.0097212173, 0.0122864884, 1.0],
    "gray": [0.5149176654, 0.5209955732, 0.5394794890, 1.0],
    "orange": [0.8307698768, 0.3094689228, 0.0047769535, 1.0],
    "raspberry": [0.3813260114, 0.0091340587, 0.1046164841, 1.0],
    "emerald": [0.0103298230, 0.2746773121, 0.2050787364, 1.0],
}
existing = {str(item.get("name", "")) for item in materials}
base = next((item for item in materials
             if item.get("name") == "Warm grey woven acoustic fabric"), None)
if base is None:
    base = next((item for item in materials
                 if re.search(r"fabric|woven|textile|cloth", str(item.get("name", "")), re.I)), None)
if base is None:
    raise SystemExit("Could not identify the Station Midi fabric material in midi.glb.")

base_name = str(base.get("name", ""))
for suffix, color in suffixes.items():
    variant_name = f"{base_name}_{suffix}"
    if variant_name in existing:
        continue
    variant = copy.deepcopy(base)
    variant["name"] = variant_name
    variant.setdefault("pbrMetallicRoughness", {})["baseColorFactor"] = color
    materials.append(variant)
    existing.add(variant_name)

missing = [f"{base_name}_{suffix}" for suffix in suffixes if f"{base_name}_{suffix}" not in existing]
if missing:
    raise SystemExit("Failed to create Station Midi color variants: " + ", ".join(missing))

json_bytes = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
chunks[json_index] = (0x4E4F534A, json_bytes)

rebuilt = bytearray(b"glTF" + struct.pack("<II", 2, 0))
for chunk_type, chunk_data in chunks:
    rebuilt += struct.pack("<II", len(chunk_data), chunk_type)
    rebuilt += chunk_data
struct.pack_into("<I", rebuilt, 8, len(rebuilt))
model_path.write_bytes(rebuilt)

# Re-open the generated GLB to catch malformed JSON/chunk output before packaging.
check = json.loads(chunks[json_index][1].decode("utf-8").rstrip(" \\0"))
check_names = {str(item.get("name", "")) for item in check.get("materials", [])}
if any(f"{base_name}_{suffix}" not in check_names for suffix in suffixes):
    raise SystemExit("Station Midi GLB color-variant verification failed.")
print("Station Midi GLB: five fabric color variants verified.")

