"""시험 지도 (ADR-0031): 공개 지도와 따로, 도면 기반 건물을 한 단지만 그려 본다.

  regions/_trials/<이름>/trial.json                          자리, 이웃 건물(외곽과 높이)
  regions/_trials/<이름>/corrections/drawing-buildings/<단지 ID>.json  도면에서 읽은 건물 (drawings.py)
  → data/build/trials/<이름>/  current.json, releases/, regions/  (웹앱은 TILES_DIR 로 이 폴더를 본다)

동 제작(build.py)과 달리 원자료를 쓰지 않는다. 땅은 높이 0 m 평면이라 등고선(ADR-0018)을 읽지도 바꾸지도 않고,
제작 상태(registers/production-status.json)·현재 릴리스·data/build/tiles 도 건드리지 않는다. `regions/_trials` 는
`build --all` 이 찾는 자리(regions/*/region.json)가 아니라서 공개 지도에 섞이지 않는다.
같은 입력이면 같은 바이트가 나온다(AG-05).
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from . import GUIDE_VERSION, PIPELINE_VERSION
from .build import SCHEMA_VERSION, _box, _json_bytes, _write, code_hash, environment
from .buildings import USE_COLORS, Building, buildings_primitive
from .crs import geom_to_5179, lonlat_to_5179, to_local, xy5179_to_lonlat
from .drawings import DRAWINGS_DIR, _local_px, apply_drawings, drawings_estimate, load_drawings
from .gltf import Material, Node, Primitive, build_glb
from .registers import load_sources, source_entry
from .release import assemble_release

TRIALS_DIR = "regions/_trials"
TRIAL_FILE = "trial.json"
FLOOR_HEIGHT_M = 3.0  # 높이를 모르는 이웃 건물은 1층으로 가정 (buildings.py 와 같은 규칙)
TEXTURE_M_PER_PX = 0.5
GROUND_COLOR, SITE_COLOR, SITE_LINE = (203, 205, 200), (190, 200, 184), (150, 158, 146)
NOTE = "시험 지도 — 공개 불가. 땅은 높이 0 m 평면이고 도로·지형·시설은 없음"


def _context_buildings(ctx: dict, origin) -> tuple[list[Building], list[str]]:
    """도면이 없는 이웃 건물: 외곽을 높이만큼 돌출 (지금 지도와 같은 방식)."""
    out, guessed = [], []
    missing = {"value": None, "basis": "missing"}
    for item in sorted(ctx.get("items") or (), key=lambda i: i["id"]):
        poly = to_local(geom_to_5179(Polygon(item["ring"]), ctx["crs"]), origin)
        if not poly.is_valid or poly.area <= 0:
            raise ValueError(f"이웃 건물 {item['id']} 의 외곽이 올바른 다각형이 아님")
        h = item.get("heightM")
        if h is None:
            guessed.append(item["id"])
            height = {"value": FLOOR_HEIGHT_M, "basis": "estimated", "note": "높이 정보 없음, 1층으로 가정"}
        else:
            height = {"value": h, "basis": "source", "source": ctx["source"], "note": "외곽 전체를 이 높이로 세움"}
        name = item.get("nameGuess")
        info = {"id": item["id"],
                "name": {"value": name, "basis": "estimated", "note": "위치로 판단한 이름"} if name else dict(missing),
                "use": dict(missing), "floors": dict(missing), "heightM": height, "tenants": dict(missing),
                "address": dict(missing), "entrances": dict(missing), "facade": dict(missing)}
        out.append(Building(key=item["id"], footprint=orient(poly, sign=1.0), info=info, base_z=-0.3,
                            top_z=float(height["value"]), color=USE_COLORS["commercial"],
                            height_kind="assumed" if h is None else "source"))
    return out, guessed


def _ground(ext, sites: list[np.ndarray], buildings: list[Building]) -> tuple[Primitive, bytes]:
    """평평한 땅 한 장과 그림 (대지와 건물 자리만 칠한다)."""
    x0, y0, x1, y1 = ext
    w, h = round((x1 - x0) / TEXTURE_M_PER_PX), round((y1 - y0) / TEXTURE_M_PER_PX)
    img = Image.new("RGB", (w, h), GROUND_COLOR)
    draw = ImageDraw.Draw(img)

    def px(ring):
        return [((x - x0) / (x1 - x0) * w, (y1 - y) / (y1 - y0) * h) for x, y in np.asarray(ring).tolist()]

    for site in sites:
        draw.polygon(px(site), fill=SITE_COLOR, outline=SITE_LINE, width=2)
    for b in buildings:
        draw.polygon(px(np.asarray(b.footprint.exterior.coords)), fill=(176, 178, 176))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    pos = np.array([[x0, y0, 0.0], [x1, y0, 0.0], [x1, y1, 0.0], [x0, y1, 0.0]])
    return Primitive(positions=pos, normals=np.tile([0.0, 0.0, 1.0], (4, 1)), indices=np.array([0, 1, 2, 0, 2, 3]),
                     material=0, uvs=np.array([[0, 1], [1, 1], [1, 0], [0, 0]], dtype=np.float32)), buf.getvalue()


def build_trial(repo_root: Path, trial_dir: Path, out_root: Path) -> dict:
    """시험 지도 하나를 만들고 {release, build, report} 를 돌려준다."""
    raw = (trial_dir / TRIAL_FILE).read_bytes()
    cfg = json.loads(raw.decode("utf-8"))
    sets = load_drawings(trial_dir)
    if not sets:
        raise ValueError(f"{trial_dir / DRAWINGS_DIR} 에 도면 자료가 없음")
    ox, oy = (round(float(v)) for v in lonlat_to_5179(*cfg["anchorLonLat"]))
    origin = (ox, oy)

    ctx = cfg.get("context") or {}
    buildings, guessed = _context_buildings(ctx, origin)
    n_context = len(buildings)
    report = apply_drawings(buildings, sets, origin, lambda x, y: np.zeros(np.shape(x)))
    sites = [_local_px(ds, ds.references["site"], ds.frame.anchor_5179() - np.asarray(origin))
             for ds in sets if "site" in ds.references]

    shapes = [b.footprint for b in buildings] + [Polygon(s) for s in sites]
    bounds = shapely.union_all(shapes).bounds
    m = float(cfg.get("marginM", 60))
    ext = (bounds[0] - m, bounds[1] - m, bounds[2] + m, bounds[3] + m)

    h = hashlib.sha256()
    h.update(f"code={code_hash()};schema={SCHEMA_VERSION};pipeline={PIPELINE_VERSION};guide={GUIDE_VERSION}\n".encode())
    h.update(Path(__file__).read_bytes().replace(b"\r\n", b"\n"))
    h.update(json.dumps(environment(), sort_keys=True).encode())
    h.update(hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest().encode())
    for ds in sets:
        h.update(f"{ds.file}={ds.file_hash}\n".encode())
    build_id = "t" + h.hexdigest()[:10]

    ground, png = _ground(ext, sites, buildings)
    mesh = buildings_primitive(buildings, 1)
    glb = build_glb([Node("terrain", [ground]),
                     Node("buildings", [mesh], extras={"kind": "buildings", "schemaVersion": SCHEMA_VERSION,
                                                       "features": [b.info for b in buildings]})],
                    [Material("ground", texture_png=png), Material("buildings", roughness=0.9)])
    build_dir = out_root / "regions" / cfg["id"] / build_id
    files: dict[str, str] = {}
    _write(build_dir / "root.glb", glb, files, build_dir)
    top = float(mesh.positions[:, 2].max())
    tileset = {"asset": {"version": "1.1", "generator": f"mytown-pipeline {PIPELINE_VERSION}"}, "geometricError": 512,
               "root": {"boundingVolume": {"box": _box(ext, -1.0, top + 1.0)}, "geometricError": 0, "refine": "REPLACE",
                        "content": {"uri": "root.glb"}}}
    _write(build_dir / "tileset.json", _json_bytes(tileset), files, build_dir)

    reg = load_sources(repo_root)
    used = [(s, max(ds.observed_at for ds in sets if ds.source == s)) for s in sorted({ds.source for ds in sets})] \
        + ([(ctx["source"], ctx.get("observedAt"))] if n_context else [])
    unknown = [s for s, _ in used if s not in reg]
    if unknown:
        raise ValueError(f"자료 대장(registers/data-sources.yaml)에 없는 자료: {unknown}")
    cx, cy = (ext[0] + ext[2]) / 2, (ext[1] + ext[3]) / 2
    lon, lat = xy5179_to_lonlat(ox + cx, oy + cy)
    entry = {"id": cfg["id"], "name": cfg["name"], "parents": list(cfg["parents"]), "code": cfg["code"], "status": "공개",
             "origin5179": [ox, oy, 0.0], "center": [0.0, 0.0, 0.0],  # 처음 볼 곳 = trial.json 의 anchorLonLat
             "bounds": [round(v, 2) for v in ext], "lonLat": [round(lon, 6), round(lat, 6)],
             "referenceDate": max(ds.observed_at for ds in sets)}
    meta_report = {"trial": True, "note": NOTE, "drawings": report,
                   "context": {"source": ctx.get("source"), "buildings": n_context, "heightMissing": guessed},
                   "estimates": [drawings_estimate(report)]
                   + ([f"이웃 건물 {n_context}동: 외곽을 대장 최고높이로 돌출한 상자 — 저층부와 고층부를 나누지 않음"] if n_context else [])
                   + ([f"높이 정보가 없는 이웃 건물 {len(guessed)}동은 1층({FLOOR_HEIGHT_M:g} m)으로 가정"] if guessed else [])}
    meta = {"schemaVersion": SCHEMA_VERSION, "build": build_id, "region": entry,
            "sources": [source_entry(reg[s], d) for s, d in used],
            "dongs": [{"code": cfg["code"], "name": cfg["name"], "parents": list(cfg["parents"])}],
            "devOnly": True, "report": meta_report, "outputs": files}
    (build_dir / "build.json").write_bytes(_json_bytes(meta))
    release, _ = assemble_release(repo_root, out_root, {cfg["id"]: build_id})
    return {"release": release, "build": build_id, "report": meta_report, "bytes": len(glb),
            "triangles": int(len(mesh.indices) // 3)}
