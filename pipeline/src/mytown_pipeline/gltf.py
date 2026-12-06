"""의존성 없는 최소 GLB 작성기.

- 타일 좌표(x=동, y=북, z=위)로 받은 정점을 glTF 규약(y가 위)으로 바꿔 쓴다:
  glTF (x, y, z) = (동, 위, -북). 3D Tiles 로더가 이를 다시 z-위로 돌린다.
- 같은 입력이면 같은 바이트를 낸다(AG-05): 시각·난수·딕셔너리 순서에 의존하지 않는다.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

import numpy as np

FLOAT = 5126
UNSIGNED_BYTE = 5121
UNSIGNED_SHORT = 5123
UNSIGNED_INT = 5125
ARRAY_BUFFER = 34962
ELEMENT_ARRAY_BUFFER = 34963


def enu_to_gltf(v: np.ndarray) -> np.ndarray:
    """(동, 북, 위) → glTF (동, 위, -북)."""
    out = np.empty_like(v, dtype=np.float32)
    out[:, 0] = v[:, 0]
    out[:, 1] = v[:, 2]
    out[:, 2] = -v[:, 1]
    return out


@dataclass
class Primitive:
    positions: np.ndarray  # (N,3) 타일 좌표(ENU)
    normals: np.ndarray  # (N,3) ENU
    indices: np.ndarray  # (M,) 정수
    material: int
    uvs: np.ndarray | None = None  # (N,2)
    colors: np.ndarray | None = None  # (N,4) uint8
    feature_ids: np.ndarray | None = None  # (N,) float32
    feature_count: int = 0
    # 응용 정점 속성 (이름은 '_'로 시작, 예: 건물 창 _WALL·_FACADE·_LABEL, ADR-0019).
    # float32 → FLOAT, uint8 → UNSIGNED_BYTE, uint16 → UNSIGNED_SHORT (정규화하지 않음)
    attributes: dict[str, np.ndarray] | None = None


@dataclass
class Node:
    name: str
    primitives: list[Primitive]
    extras: dict | None = None


@dataclass
class Material:
    name: str
    base_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    texture_png: bytes | None = None
    roughness: float = 1.0
    double_sided: bool = False


@dataclass
class _Builder:
    bin: bytearray = field(default_factory=bytearray)
    buffer_views: list = field(default_factory=list)
    accessors: list = field(default_factory=list)

    def _align(self):
        while len(self.bin) % 4:
            self.bin.append(0)

    def view(self, data: bytes, target: int | None) -> int:
        self._align()
        bv = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        self.bin.extend(data)
        self.buffer_views.append(bv)
        return len(self.buffer_views) - 1

    def accessor(self, arr: np.ndarray, component: int, typ: str, target: int | None,
                 normalized: bool = False, minmax: bool = False) -> int:
        bv = self.view(np.ascontiguousarray(arr).tobytes(), target)
        acc = {"bufferView": bv, "componentType": component, "count": int(arr.shape[0]), "type": typ}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def build_glb(nodes: list[Node], materials: list[Material]) -> bytes:
    b = _Builder()
    gl_materials, textures, images, samplers = [], [], [], []
    for m in materials:
        pbr = {"baseColorFactor": [round(c, 4) for c in m.base_color], "metallicFactor": 0.0,
               "roughnessFactor": m.roughness}
        if m.texture_png is not None:
            if not samplers:
                samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
            bv = b.view(m.texture_png, None)
            images.append({"bufferView": bv, "mimeType": "image/png"})
            textures.append({"sampler": 0, "source": len(images) - 1})
            pbr["baseColorTexture"] = {"index": len(textures) - 1}
        mat = {"name": m.name, "pbrMetallicRoughness": pbr}
        if m.double_sided:
            mat["doubleSided"] = True
        gl_materials.append(mat)

    gl_meshes, gl_nodes = [], []
    uses_features = False
    for node in nodes:
        prims = []
        for p in node.primitives:
            if p.indices.size == 0:
                continue
            attrs = {
                "POSITION": b.accessor(enu_to_gltf(p.positions), FLOAT, "VEC3", ARRAY_BUFFER, minmax=True),
                "NORMAL": b.accessor(enu_to_gltf(p.normals), FLOAT, "VEC3", ARRAY_BUFFER),
            }
            if p.uvs is not None:
                attrs["TEXCOORD_0"] = b.accessor(p.uvs.astype(np.float32), FLOAT, "VEC2", ARRAY_BUFFER)
            if p.colors is not None:
                attrs["COLOR_0"] = b.accessor(p.colors.astype(np.uint8), UNSIGNED_BYTE, "VEC4", ARRAY_BUFFER,
                                              normalized=True)
            for name in sorted(p.attributes or {}):
                arr = p.attributes[name]
                if not name.startswith("_") or arr.shape[0] != p.positions.shape[0]:
                    raise ValueError(f"응용 정점 속성 {name} 이름이나 개수가 올바르지 않습니다")
                comp = {np.dtype(np.float32): FLOAT, np.dtype(np.uint8): UNSIGNED_BYTE,
                        np.dtype(np.uint16): UNSIGNED_SHORT}[arr.dtype]
                typ = "SCALAR" if arr.ndim == 1 else f"VEC{arr.shape[1]}"
                attrs[name] = b.accessor(arr, comp, typ, ARRAY_BUFFER)
            prim = {"attributes": attrs, "material": p.material, "mode": 4}
            if p.feature_ids is not None:
                attrs["_FEATURE_ID_0"] = b.accessor(p.feature_ids.astype(np.float32), FLOAT, "SCALAR",
                                                    ARRAY_BUFFER)
                prim["extensions"] = {"EXT_mesh_features": {"featureIds": [
                    {"featureCount": int(p.feature_count), "attribute": 0}]}}
                uses_features = True
            # 정점이 65,536개보다 적으면 16비트 색인 (용량 절반)
            if int(p.positions.shape[0]) <= 65536:
                prim["indices"] = b.accessor(p.indices.astype(np.uint16), UNSIGNED_SHORT, "SCALAR",
                                             ELEMENT_ARRAY_BUFFER)
            else:
                prim["indices"] = b.accessor(p.indices.astype(np.uint32), UNSIGNED_INT, "SCALAR",
                                             ELEMENT_ARRAY_BUFFER)
            prims.append(prim)
        if not prims:
            continue
        gl_meshes.append({"name": node.name, "primitives": prims})
        gl_node = {"name": node.name, "mesh": len(gl_meshes) - 1}
        if node.extras is not None:
            gl_node["extras"] = node.extras
        gl_nodes.append(gl_node)

    doc = {
        "asset": {"version": "2.0", "generator": "mytown-pipeline"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(gl_nodes)))}],
        "nodes": gl_nodes,
        "meshes": gl_meshes,
        "materials": gl_materials,
        "accessors": b.accessors,
        "bufferViews": b.buffer_views,
        "buffers": [{"byteLength": 0}],
    }
    if textures:
        doc["textures"] = textures
        doc["images"] = images
        doc["samplers"] = samplers
    if uses_features:
        doc["extensionsUsed"] = ["EXT_mesh_features"]

    b._align()
    doc["buffers"][0]["byteLength"] = len(b.bin)
    js = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    bin_bytes = bytes(b.bin)
    total = 12 + 8 + len(js) + 8 + len(bin_bytes)
    out = bytearray()
    out += struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(js), 0x4E4F534A) + js
    out += struct.pack("<II", len(bin_bytes), 0x004E4942) + bin_bytes
    return bytes(out)


def read_glb_json(data: bytes) -> dict:
    """시험·검증용: GLB의 JSON 청크를 읽는다."""
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or total != len(data):
        raise ValueError("GLB 헤더가 올바르지 않습니다")
    length, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A:
        raise ValueError("첫 청크가 JSON이 아닙니다")
    return json.loads(data[20:20 + length])
