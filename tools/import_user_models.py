"""Optimize the supplied Sketchfab GLBs for the Alice Control viewer.

Only data used by the viewer is retained: scene geometry and base-colour maps.
The original Sketchfab licences and links are recorded in THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import json
import struct
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
INPUTS = {
    "mini-1": Path(r"D:\Загрузки\Yandex_Station_Color_Variants\Station_Mini_ALL_COLORS.glb"),
    "lite-1": Path(r"D:\Загрузки\Yandex_Station_Color_Variants\Station_Light_ALL_COLORS.glb"),
    "midi": Path(r"D:\Загрузки\Yandex_Station_Color_Variants\Station_Midi_ALL_COLORS.glb"),
}
OUTPUT = ROOT / "models" / "glb"


def read_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    if data[:4] != b"glTF" or struct.unpack_from("<I", data, 4)[0] != 2:
        raise ValueError(f"Not a GLB 2.0 file: {path}")
    offset, doc, binary = 12, None, None
    while offset + 8 <= len(data):
        length, kind = struct.unpack_from("<II", data, offset)
        start = offset + 8
        chunk = data[start:start + length]
        offset = start + length
        if kind == 0x4E4F534A:
            doc = json.loads(chunk.rstrip(b" \t\r\n\0").decode("utf-8"))
        elif kind == 0x004E4942:
            binary = chunk
    if doc is None or binary is None:
        raise ValueError(f"Missing GLB chunks: {path}")
    return doc, binary


def encode_glb(doc: dict, binary: bytes) -> bytes:
    doc["buffers"] = [{"byteLength": len(binary)}]
    json_chunk = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_chunk += b" " * (-len(json_chunk) % 4)
    binary_chunk = binary + b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(json_chunk) + 8 + len(binary_chunk)
    return (b"glTF" + struct.pack("<II", 2, total)
            + struct.pack("<II", len(json_chunk), 0x4E4F534A) + json_chunk
            + struct.pack("<II", len(binary_chunk), 0x004E4942) + binary_chunk)


def optimize(path: Path, output: Path) -> int:
    doc, old_binary = read_glb(path)
    old_materials = doc.get("materials", [])
    used_material_ids = {
        primitive.get("material", 0)
        for mesh in doc.get("meshes", [])
        for primitive in mesh.get("primitives", [])
    }
    # Keep matching colour variants for the materials actually present in the scene.
    base_names = [old_materials[i].get("name", "") for i in used_material_ids if i < len(old_materials)]
    used_material_ids |= {
        i for i, material in enumerate(old_materials)
        if any(material.get("name", "").startswith(base + "_") for base in base_names if base)
    }
    used_material_ids = sorted(used_material_ids)

    old_textures = doc.get("textures", [])
    old_images = doc.get("images", [])
    base_texture_ids: set[int] = set()
    for i in used_material_ids:
        material = old_materials[i]
        pbr = material.get("pbrMetallicRoughness", {})
        reference = pbr.get("baseColorTexture")
        if reference and "index" in reference:
            base_texture_ids.add(reference["index"])

    wanted_images = sorted({old_textures[i]["source"] for i in base_texture_ids})
    new_binary = bytearray()
    view_map: dict[int, int] = {}
    new_views: list[dict] = []

    def append_view(view_id: int) -> int:
        if view_id in view_map:
            return view_map[view_id]
        source = doc["bufferViews"][view_id]
        start = source.get("byteOffset", 0)
        chunk = old_binary[start:start + source["byteLength"]]
        new_binary.extend(b"\0" * (-len(new_binary) % 4))
        copied = {k: v for k, v in source.items() if k != "byteOffset"}
        copied["buffer"] = 0
        copied["byteOffset"] = len(new_binary)
        new_views.append(copied)
        new_binary.extend(chunk)
        view_map[view_id] = len(new_views) - 1
        return view_map[view_id]

    # Compact all attributes/index buffers, retaining interleaved data as-is.
    used_accessor_ids = set()
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            primitive.pop("extensions", None)
            primitive["attributes"].pop("TANGENT", None)
            used_accessor_ids.update(primitive.get("attributes", {}).values())
            if "indices" in primitive:
                used_accessor_ids.add(primitive["indices"])
    accessor_map: dict[int, int] = {}
    new_accessors = []
    for old_id in sorted(used_accessor_ids):
        accessor = dict(doc["accessors"][old_id])
        if "bufferView" in accessor:
            accessor["bufferView"] = append_view(accessor["bufferView"])
        if "sparse" in accessor:
            # Supplied models use dense accessors; preserve sparse assets safely if present.
            sparse = accessor["sparse"]
            for key in ("indices", "values"):
                view = sparse[key].get("bufferView")
                if view is not None:
                    sparse[key]["bufferView"] = append_view(view)
        accessor_map[old_id] = len(new_accessors)
        new_accessors.append(accessor)
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            primitive["attributes"] = {key: accessor_map[value] for key, value in primitive["attributes"].items()}
            if "indices" in primitive:
                primitive["indices"] = accessor_map[primitive["indices"]]

    # Keep only referenced diffuse images; resize to 1024 px and encode compactly.
    image_map: dict[int, int] = {}
    new_images = []
    for old_id in wanted_images:
        image = old_images[old_id]
        if "bufferView" not in image:
            raise ValueError("An external image cannot be embedded in the supplied GLB")
        source_view = doc["bufferViews"][image["bufferView"]]
        start = source_view.get("byteOffset", 0)
        raw = old_binary[start:start + source_view["byteLength"]]
        with Image.open(BytesIO(raw)) as opened:
            opened = ImageOps.exif_transpose(opened)
            if max(opened.size) > 1024:
                opened.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            has_alpha = opened.mode in ("RGBA", "LA") or "transparency" in opened.info
            output_bytes = BytesIO()
            if has_alpha:
                opened.convert("RGBA").save(output_bytes, format="PNG", optimize=True)
                mime = "image/png"
            else:
                opened.convert("RGB").save(output_bytes, format="JPEG", quality=88, optimize=True, progressive=True)
                mime = "image/jpeg"
        payload = output_bytes.getvalue()
        new_binary.extend(b"\0" * (-len(new_binary) % 4))
        view_id = len(new_views)
        new_views.append({"buffer": 0, "byteOffset": len(new_binary), "byteLength": len(payload)})
        new_binary.extend(payload)
        image_map[old_id] = len(new_images)
        new_images.append({"bufferView": view_id, "mimeType": mime, **({"name": image["name"]} if image.get("name") else {})})

    texture_map: dict[int, int] = {}
    new_textures = []
    for old_id in sorted(base_texture_ids):
        texture = old_textures[old_id]
        item = {key: value for key, value in texture.items() if key not in ("source", "extensions")}
        item["source"] = image_map[texture["source"]]
        texture_map[old_id] = len(new_textures)
        new_textures.append(item)

    material_map: dict[int, int] = {}
    new_materials = []
    for old_id in used_material_ids:
        material = json.loads(json.dumps(old_materials[old_id]))
        # Drop maps the app does not render; retain diffuse colour and color variants.
        material.pop("normalTexture", None)
        material.pop("occlusionTexture", None)
        material.pop("emissiveTexture", None)
        pbr = material.get("pbrMetallicRoughness", {})
        pbr.pop("metallicRoughnessTexture", None)
        if "baseColorTexture" in pbr:
            pbr["baseColorTexture"]["index"] = texture_map[pbr["baseColorTexture"]["index"]]
        material_map[old_id] = len(new_materials)
        new_materials.append(material)
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            if "material" in primitive:
                primitive["material"] = material_map[primitive["material"]]

    for accessor in new_accessors:
        if "bufferView" in accessor:
            accessor["bufferView"] = int(accessor["bufferView"])
    doc["accessors"] = new_accessors
    doc["bufferViews"] = new_views
    doc["materials"] = new_materials
    doc["textures"] = new_textures
    doc["images"] = new_images
    doc["samplers"] = doc.get("samplers", [])
    if not new_textures:
        doc.pop("textures", None)
        doc.pop("images", None)
        doc.pop("samplers", None)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encode_glb(doc, bytes(new_binary)))
    return output.stat().st_size


if __name__ == "__main__":
    for slug, source in INPUTS.items():
        destination = OUTPUT / f"{slug}.glb"
        print(f"{slug}: {source.stat().st_size:,} -> {optimize(source, destination):,} bytes")
