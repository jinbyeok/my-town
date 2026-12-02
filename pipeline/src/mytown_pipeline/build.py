"""동 단위 기본 제작 (PR-04): 원자료 → 동 빌드. 여러 동 빌드를 묶는 릴리스 조립은 release.py.

산출물 (out = data/build/tiles):
  regions/<동>/<빌드>/tileset.json   3D Tiles 1.1, 동 원점 기준 m, z=정표고
  regions/<동>/<빌드>/root.glb        원경: 성긴 지형 + 큰 건물
  regions/<동>/<빌드>/t/<i>_<j>.glb   근경: 지형 + 지면 그림 + 건물 (i, j = EPSG:5179 전역 타일 번호)
  regions/<동>/<빌드>/build.json      릴리스 조립에 쓰는 동 정보 (manifest 항목, 출처, 주변 동)

빌드 폴더 이름은 입력 해시에서 나온다. 같은 입력이면 같은 이름·같은 바이트이고(AG-05), 한 번 만든
빌드는 고치지 않는다 (DR-05).

이음매 없이 잇기:
- 타일 격자는 EPSG:5179 절대 좌표에 정렬한다. 동 원점도 타일 크기의 배수다.
- 지형 칸(8 m)과 건물은 중심점이 속한 법정동 하나에만 그린다. 여러 동 경계에 걸치면 코드가 가장 작은
  동, 어느 동 안에도 없으면 1 m 안에 있는 동이 맡는다.
- 표고는 전역 고정 블록(contours.py)에서 뽑으므로 같은 위치는 어느 동을 제작해도 같은 높이다.
그래서 동을 따로 제작해도 이웃 동과 틈·겹침 없이 맞물린다.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import shapely

from . import GUIDE_VERSION, PIPELINE_VERSION
from .buildings import BuildingReader, buildings_primitive, footprints_union
from .config import Region
from .crs import HORIZONTAL, VERTICAL, to_local, xy5179_to_lonlat
from .gltf import Material, Node, build_glb
from .groundtex import render_ground
from .landcover import landcover_from_vworld
from .linear import ROAD_WIDTH, STREAM_WIDTH, SurfaceBuilder, union_polygons
from .register import BuildingRegister, codes_of_buildings
from .registers import load_sources, source_entry
from .sources import Dem, fill_nan, load_vworld, sha256_file
from .terrain import cell_centers, terrain_primitive

SCHEMA_VERSION = 1


class FlatDem:
    """개발용: 표고 자료가 없을 때 0 m 평면. 이 경우 빌드는 공개할 수 없다고 표시된다."""

    def sample(self, x, y):
        return np.zeros(np.shape(x))

    def describe(self):
        return {"files": [], "crs": [], "resolution_m": [], "note": "표고 자료 없음 — 평면(0 m)으로 대체, 공개 불가"}


@dataclass
class BuildResult:
    build: str
    build_dir: Path
    report: dict
    entry: dict
    files: dict[str, str] = field(default_factory=dict)  # 빌드 폴더 기준 상대 경로 -> sha256
    reused: bool = False


def _write(path: Path, data: bytes, files: dict, base: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    files[str(path.relative_to(base)).replace(os.sep, "/")] = hashlib.sha256(data).hexdigest()


def _json_bytes(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# 동 빌드 산출물에 영향을 주지 않는 모듈 (명령줄·릴리스 조립·조사). 바꿔도 동을 다시 만들지 않는다.
_NOT_OUTPUT_CODE = {"__main__.py", "cli.py", "release.py", "survey.py"}


def code_hash() -> str:
    """파이프라인 코드 해시. 코드가 바뀌면 빌드 ID도 바뀌어 기존 빌드를 덮어쓰지 않는다 (DR-05)."""
    h = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.name in _NOT_OUTPUT_CODE:
            continue
        h.update(path.name.encode())
        h.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def environment() -> dict[str, str]:
    """산출물 바이트에 영향을 주는 실행 환경. 빌드 ID와 보고서에 들어간다 (AG-05)."""
    import platform

    import mapbox_earcut
    import PIL
    import pyproj
    import rasterio

    from importlib.metadata import version

    return {
        "python": ".".join(platform.python_version_tuple()[:2]),
        "numpy": np.__version__,
        "shapely": shapely.__version__,
        "pyproj": pyproj.__version__,
        "proj": pyproj.proj_version_str,
        "rasterio": rasterio.__version__,
        "gdal": rasterio.__gdal_version__,
        "pillow": PIL.__version__,
        "mapbox_earcut": version(mapbox_earcut.__name__),
    }


def inputs_hash(region: Region, raw_hashes: dict[str, str]) -> str:
    h = hashlib.sha256()
    h.update(f"code={code_hash()}\n".encode())
    h.update(json.dumps(environment(), sort_keys=True).encode())
    for name in sorted(raw_hashes):
        h.update(f"{name}={raw_hashes[name]}\n".encode())
    h.update(region.config_text.encode("utf-8"))
    h.update(json.dumps(asdict(region.params), sort_keys=True).encode())
    h.update(f"pipeline={PIPELINE_VERSION};guide={GUIDE_VERSION}".encode())
    return h.hexdigest()


class Ownership:
    """점이 어느 법정동에 속하는지. 경계가 겹치면 코드가 작은 동, 틈이면 1 m 안의 동 (코드 순)."""

    TOL = 1.0

    def __init__(self, dongs: dict[str, object]):
        self.dongs = sorted(dongs.items())
        for _, g in self.dongs:
            shapely.prepare(g)

    def owners(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        out = np.full(x.size, "", dtype=object)
        if x.size == 0:
            return out
        box = shapely.box(x.min(), y.min(), x.max(), y.max()).buffer(self.TOL)
        cands = [(c, g) for c, g in self.dongs if g.intersects(box)]
        todo = np.ones(x.size, dtype=bool)
        for c, g in cands:
            if not todo.any():
                break
            idx = np.nonzero(todo)[0]
            hit = shapely.contains_xy(g, x[idx], y[idx])
            out[idx[hit]] = c
            todo[idx[hit]] = False
        if todo.any():
            for c, g in cands:
                idx = np.nonzero(todo)[0]
                if idx.size == 0:
                    break
                hit = shapely.dwithin(g, shapely.points(x[idx], y[idx]), self.TOL)
                out[idx[hit]] = c
                todo[idx[hit]] = False
        return out


def _dong_polygons(vw, loc) -> tuple[dict[str, object], list[dict]]:
    """주변 동 경계(지역 좌표)와 검색 색인용 정보."""
    polys: dict[str, object] = {}
    info: list[dict] = []
    for f in [vw.boundary, *vw.layers.get("neighbors", [])]:
        code = str(f.props.get("emd_cd", "")).strip()
        if not code or code in polys:
            continue
        polys[code] = loc(f.geom)
        parts = str(f.props.get("full_nm", "")).split()
        if parts:
            info.append({"code": code, "name": parts[-1], "parents": parts[:-1]})
    return polys, sorted(info, key=lambda d: d["code"])


def _root_texture_px(extent, m_per_px: float, max_px: int) -> int:
    span = max(extent[2] - extent[0], extent[3] - extent[1])
    px = 2 ** math.ceil(math.log2(max(1.0, span / m_per_px)))
    return int(min(max_px, max(128, px)))


def choose_dem(raw_dir: Path, contour_dem, allow_missing_dem: bool):
    """표고 자료 고르기: 등고선(전국) → 동 폴더의 DEM 래스터 → (개발용) 평면."""
    dem_dir = raw_dir / "ngii-dem"
    raster = None
    if dem_dir.exists() and any(p.suffix.lower() in Dem.SUFFIXES for p in dem_dir.rglob("*")):
        raster = Dem.from_directory(dem_dir)
    if contour_dem is not None:
        contour_dem.fallback = raster
        return contour_dem, raster
    if raster is not None:
        return raster, raster
    if allow_missing_dem:
        return FlatDem(), None
    raise FileNotFoundError(
        f"표고 자료가 없습니다: 등고선(--contours) 또는 {dem_dir} 의 DEM 파일이 필요합니다 (docs/data-acquisition.md).")


def build_region(
    region: Region,
    repo_root: Path,
    raw_root: Path,
    out_root: Path,
    contour_dem=None,
    landcover=None,
    allow_missing_dem: bool = False,
    reuse: bool = True,
    log=None,
) -> BuildResult:
    P = region.params
    T = P.tile_size_m
    raw_dir = raw_root / region.id
    vw = load_vworld(raw_dir)
    dem, raster = choose_dem(raw_dir, contour_dem, allow_missing_dem)
    dem_ok = not isinstance(dem, FlatDem)

    # 원점: 동 중심에 가까운 타일 크기 배수 (이웃 동과 정점이 정확히 겹치게)
    boundary_abs = vw.boundary.geom
    c = boundary_abs.centroid
    origin = (round(c.x / T) * T, round(c.y / T) * T)
    ox, oy = origin

    def loc(g):
        return to_local(g, origin)

    inside = loc(boundary_abs)
    region_code = str(vw.boundary.props.get("emd_cd", region.code or "")).strip()
    dong_polys, dong_info = _dong_polygons(vw, loc)
    dong_polys.setdefault(region_code, inside)
    own = Ownership(dong_polys)

    # 타일 범위 (전역 번호). 동 경계에서 1칸 바깥까지 — 소유 칸이 경계 밖으로 조금 나갈 수 있다
    bminx, bminy, bmaxx, bmaxy = boundary_abs.buffer(P.terrain_step_m).bounds
    i0, j0 = math.floor(bminx / T), math.floor(bminy / T)
    i1, j1 = math.floor(bmaxx / T) + 1, math.floor(bmaxy / T) + 1
    full_abs = (i0 * T, j0 * T, i1 * T, j1 * T)
    full = (full_abs[0] - ox, full_abs[1] - oy, full_abs[2] - ox, full_abs[3] - oy)

    raw_hashes = dict(vw.file_hashes)
    if contour_dem is not None:
        raw_hashes["ngii-contour/blocks"] = contour_dem.prepare(
            (full_abs[0] - T, full_abs[1] - T, full_abs[2] + T, full_abs[3] + T))
    if raster is not None:
        dem_dir = raw_dir / "ngii-dem"
        for p in raster.paths:
            raw_hashes[f"ngii-dem/{p.relative_to(dem_dir).as_posix()}"] = sha256_file(p)
    # 지표 피복 (ADR-0008): 여러 동이 같은 원자료를 쓰므로 이웃 동과 지면 그림이 이어진다
    lc = landcover.read(full_abs) if landcover is not None else None
    if lc is not None:
        raw_hashes.update(lc.file_hashes)
    if lc is None or not lc.classes:  # 토지피복지도가 없으면 브이월드 숲·공원·주차면으로 대신한다
        lc = landcover_from_vworld(vw.layers)
    # 건물 높이 근거 (ADR-0009): 건물이 놓인 필지의 법정동마다 그 동의 건축물대장 표제부
    register = BuildingRegister(raw_root).load(codes_of_buildings(vw.layers.get("buildings", [])),
                                               fallback=(region_code + "00")[:10] if len(region_code) == 8 else region_code)
    raw_hashes.update(register.file_hashes)
    ih = inputs_hash(region, raw_hashes)
    build_id = f"b{ih[:10]}"
    build_dir = out_root / "regions" / region.id / build_id
    if reuse and (build_dir / "build.json").exists():
        meta = json.loads((build_dir / "build.json").read_text(encoding="utf-8"))
        return BuildResult(build=build_id, build_dir=build_dir, report=meta["report"], entry=meta["region"],
                           files=meta["outputs"], reused=True)

    missing_dem = {"count": 0}

    def sample_local(x, y):
        z = dem.sample(np.asarray(x) + ox, np.asarray(y) + oy)
        z, n = fill_nan(z)
        missing_dem["count"] += n
        return z

    def sample_pad(x, y):  # 법선용 바깥 표본: 결측으로 세지 않는다
        return dem.sample(np.asarray(x) + ox, np.asarray(y) + oy)

    area = inside.buffer(region.buffer_m)
    near = inside.buffer(3 * P.terrain_step_m)  # 지면 그림을 그릴 범위 (소유 칸이 경계 밖으로 나가는 폭보다 넓게)

    # 건물: 대표점이 이 동에 속하는 것만 (공개 범위 = 동 경계)
    reader = BuildingReader(source_id="vworld-2d:" + vw.layer_ids.get("buildings", "?"), floor_height=P.floor_height_m,
                            register=register)
    all_buildings = reader.read(vw.layers.get("buildings", []), loc, sample_local)
    if all_buildings:
        reps = shapely.point_on_surface([b.footprint for b in all_buildings])
        owners = own.owners(shapely.get_x(reps), shapely.get_y(reps))
    else:
        owners = np.array([], dtype=object)
    buildings = sorted((b for b, o in zip(all_buildings, owners) if o == region_code), key=lambda b: b.key)
    nearby = [b for b in all_buildings if b.footprint.intersects(near)]

    # 도로 면: 정밀도로지도 차도구간(출처 면) + 그 밖은 중심선·도로폭 추정
    carriageway = union_polygons(vw.layers.get("carriageway", []), loc)
    sidewalks = union_polygons(vw.layers.get("sidewalk", []), loc).intersection(near)
    centerline_role = "roadCenterlines" if vw.layers.get("roadCenterlines") else "roads"
    roads_b = SurfaceBuilder(P.default_road_width_m, ROAD_WIDTH)
    roads_est = roads_b.build(vw.layers.get(centerline_role, []), loc)
    roads = shapely.union_all([roads_est, carriageway]).intersection(near)
    water_b = SurfaceBuilder(P.default_stream_width_m, STREAM_WIDTH)
    water = water_b.build(vw.layers.get("water", []), loc).intersection(near)
    footprints = footprints_union(nearby)
    boundaries = shapely.union_all([g.boundary for g in dong_polys.values()]).intersection(area)

    build_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    terrain_mat, building_mat = 0, 1

    def materials(tex: bytes) -> list[Material]:
        return [Material("ground", texture_png=tex), Material("buildings", roughness=0.9)]

    lc_local = {cls: loc(g).intersection(near) for cls, g in lc.classes.items()} if lc is not None else {}
    lc_local = {cls: g for cls, g in lc_local.items() if not g.is_empty}
    ground_layers = {"landcover": lc_local, "roads": roads, "sidewalks": sidewalks, "water": water,
                     "footprints": footprints, "boundaries": boundaries}

    def owned_cells(ext, step):
        cx, cy = cell_centers(ext, step)
        return (own.owners(cx, cy) == region_code).reshape(cx.shape)

    children = []
    zmin_all, zmax_all = math.inf, -math.inf
    tile_count = 0
    cells_total = 0
    for i in range(i0, i1):
        for j in range(j0, j1):
            ext = (i * T - ox, j * T - oy, (i + 1) * T - ox, (j + 1) * T - oy)
            box = shapely.box(*ext)
            if not box.intersects(near):
                continue
            tb = [b for b in buildings if box.contains(b.footprint.representative_point())]
            mask = owned_cells(ext, P.terrain_step_m)
            if not mask.any() and not tb:
                continue
            terr, st = terrain_primitive(ext, P.terrain_step_m, sample_local, terrain_mat, owned=mask,
                                         sample_pad=sample_pad)
            nodes = []
            if terr is not None:
                nodes.append(Node("terrain", [terr]))
                cells_total += st["cells"]
            bp = buildings_primitive(tb, building_mat)
            if bp is not None:
                nodes.append(Node("buildings", [bp], extras={
                    "kind": "buildings", "schemaVersion": SCHEMA_VERSION, "features": [b.info for b in tb]}))
            tex = render_ground(ext, int(round(T / P.texture_m_per_px)), ground_layers, origin)
            glb = build_glb(nodes, materials(tex))
            name = f"t/{i}_{j}.glb"
            _write(build_dir / name, glb, files, build_dir)
            zlo = min([st["zmin"]] + [b.base_z for b in tb]) - 1.0
            zhi = max([st["zmax"]] + [b.top_z for b in tb]) + 1.0
            zmin_all, zmax_all = min(zmin_all, zlo), max(zmax_all, zhi)
            children.append({
                "boundingVolume": {"box": _box(ext, zlo, zhi)},
                "geometricError": 0,
                "content": {"uri": name},
            })
            tile_count += 1

    # 원경 루트: 성긴 지형(같은 소유 규칙) + 큰 건물(단순화)
    big = [b for b in buildings if b.footprint.area >= P.root_min_building_area_m2]
    mask = owned_cells(full, P.root_terrain_step_m)
    terr, st = terrain_primitive(full, P.root_terrain_step_m, sample_local, terrain_mat, owned=mask,
                                     sample_pad=sample_pad)
    nodes = [Node("terrain", [terr])] if terr is not None else []
    bp = buildings_primitive(big, building_mat, simplify=1.5)
    if bp is not None:
        nodes.append(Node("buildings", [bp], extras={
            "kind": "buildings", "schemaVersion": SCHEMA_VERSION, "features": [b.info for b in big]}))
    tex = render_ground(full, _root_texture_px(full, P.root_texture_m_per_px, P.root_texture_px), ground_layers, origin)
    _write(build_dir / "root.glb", build_glb(nodes, materials(tex)), files, build_dir)
    if terr is not None:
        zmin_all = min(zmin_all, st["zmin"] - 1.0)
        zmax_all = max(zmax_all, st["zmax"] + 1.0)

    # 시 전체를 볼 때 쓰는 가장 먼 단계: 더 성긴 지형 + 아주 큰 건물만 (건물 정보 없음 → 가볍게)
    far_b = [b for b in buildings if b.footprint.area >= P.far_min_building_area_m2]
    mask = owned_cells(full, P.far_terrain_step_m)
    terr, st = terrain_primitive(full, P.far_terrain_step_m, sample_local, terrain_mat, owned=mask,
                                 sample_pad=sample_pad)
    nodes = [Node("terrain", [terr])] if terr is not None else []
    bp = buildings_primitive(far_b, building_mat, simplify=P.far_simplify_m)
    if bp is not None:
        bp.feature_ids = None
        nodes.append(Node("buildings-far", [bp]))
    tex = render_ground(full, _root_texture_px(full, P.far_texture_m_per_px, P.root_texture_px // 2), ground_layers,
                         origin)
    _write(build_dir / "far.glb", build_glb(nodes, materials(tex)), files, build_dir)
    if terr is not None:
        zmin_all = min(zmin_all, st["zmin"] - 1.0)
        zmax_all = max(zmax_all, st["zmax"] + 1.0)
    if not math.isfinite(zmin_all):
        zmin_all, zmax_all = 0.0, 1.0

    bv = {"box": _box(full, zmin_all, zmax_all)}
    tileset = {
        "asset": {"version": "1.1", "generator": f"mytown-pipeline {PIPELINE_VERSION}"},
        "geometricError": 512,
        "root": {
            "boundingVolume": bv,
            "geometricError": 96,
            "refine": "REPLACE",
            "content": {"uri": "far.glb"},
            "children": [{
                "boundingVolume": bv,
                "geometricError": 24,
                "refine": "REPLACE",
                "content": {"uri": "root.glb"},
                "children": children,
            }],
        },
    }
    _write(build_dir / "tileset.json", _json_bytes(tileset), files, build_dir)

    # 출처 (DR-04-3): 자료 대장에서 가져온다
    ref_date = str(vw.manifest.get("fetchedAt", ""))[:10] or None
    reg = load_sources(repo_root)
    sources = [source_entry(reg["vworld-2d"], ref_date)]
    if contour_dem is not None and "ngii-contour" in reg:
        sources.append(source_entry(reg["ngii-contour"], None))
    if raster is not None and (contour_dem is None or contour_dem.fallback_blocks):
        sources.append(source_entry(reg["ngii-dem"], None))
    if lc_local and lc.source == "me-landcover" and "me-landcover" in reg:
        sources.append(source_entry(reg["me-landcover"], None))
    height_kinds = {k: 0 for k in ("register", "register-estimated", "source", "floors", "assumed")}
    for b in buildings:
        height_kinds[b.height_kind] += 1
    if height_kinds["register"] + height_kinds["register-estimated"] and "molit-building-register" in reg:
        sources.append(source_entry(reg["molit-building-register"], None))

    lon, lat = xy5179_to_lonlat(ox + inside.centroid.x, oy + inside.centroid.y)
    rp = inside.representative_point()
    center_z = float(sample_local(np.array([rp.x]), np.array([rp.y]))[0])
    entry = {
        "id": region.id,
        "name": region.name,
        "parents": list(region.parents),
        "code": region_code,
        "status": "공개",
        "origin5179": [ox, oy, 0.0],
        "center": [round(rp.x, 2), round(rp.y, 2), round(center_z, 2)],
        "bounds": [round(v, 2) for v in inside.bounds],
        "lonLat": [round(lon, 6), round(lat, 6)],
        "referenceDate": ref_date,
    }

    est_floors = height_kinds["floors"]
    dem_desc = dem.describe()
    estimates = [
        "도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정",
        "하천 면: 하천망 선 + 기본 폭으로 추정",
        f"건물 높이: 층수 기반 추정 {est_floors}동, 1층 가정 {height_kinds['assumed']}동",
    ]
    if height_kinds["register-estimated"]:
        estimates.append(f"건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 {height_kinds['register-estimated']}동")
    if contour_dem is not None:
        estimates.append("지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평")
    if lc_local and lc.source == "me-landcover":
        estimates.append("지면 색: 토지피복지도 영상 판독 기준일의 피복 — 이후 공사·개발 미반영, 도로·건물 경계와 수 m 어긋날 수 있음")
    elif lc_local:
        estimates.append("지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 "
                         "공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, "
                         "공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함")
    if lc_local:
        lc_report = {**lc.report(), "available": True, "areaInRegionM2": {
            cls: round(float(g.intersection(inside).area)) for cls, g in lc_local.items()}}
    else:
        lc_report = {"available": False, "note": "지표 피복 자료 없음 — 지면을 한 가지 색으로 그림",
                     **({"vworld": lc.report()} if lc is not None else {})}
    report = {
        "region": region.id,
        "code": region_code,
        "build": build_id,
        "pipelineVersion": PIPELINE_VERSION,
        "guideVersion": GUIDE_VERSION,
        "inputsHash": ih,
        "environment": environment(),
        "rawFiles": raw_hashes,
        "referenceDate": ref_date,
        "origin5179": [ox, oy],
        "dem": {**dem_desc, "missingSamples": missing_dem["count"], "available": dem_ok},
        "buildings": {
            "inRegion": len(buildings),
            "read": reader.counts["total"],
            "fieldsUsed": reader.fields_used(),
            "heightRegister": height_kinds["register"],
            "heightRegisterAreaMatched": height_kinds["register-estimated"],
            "heightSource": height_kinds["source"],
            "heightEstimatedFromFloors": est_floors,
            "heightAssumedOneFloor": height_kinds["assumed"],
            "register": register.report() if register else {"available": False,
                                                              "note": "건축물대장 표제부 없음 (tools/fetch-building-register.mjs)"},
            "withoutIdInSource": reader.counts["no_id"],
        },
        "roads": {**roads_b.report(), "centerlineLayer": vw.layer_ids.get(centerline_role),
                  "carriagewayPolygons": len(vw.layers.get("carriageway", [])),
                  "sidewalkPolygons": len(vw.layers.get("sidewalk", []))},
        "water": water_b.report(),
        "landcover": lc_report,
        "tiles": {"detail": tile_count, "tileSizeM": T, "terrainCells": cells_total},
        "comparison": {
            "aerial": "미실시 (PR-05, 다음 단계)",
            "street": "미실시 (PR-06) — 보행 공개 대상 없음",
        },
        "estimates": estimates,
        "verdict": "기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기" if dem_ok
        else "개발용 — 표고 자료 없음, 공개 불가",
    }
    meta = {
        "schemaVersion": SCHEMA_VERSION,
        "build": build_id,
        "region": entry,
        "sources": sources,
        "dongs": dong_info,
        "devOnly": None if dem_ok else "표고 자료 없이 만든 개발용 빌드 — 공개 불가",
        "report": report,
        "outputs": files,
    }
    # build.json 은 마지막에 쓴다: 이 파일이 있으면 완성된 빌드 (중간에 멈춘 빌드는 다시 만든다)
    tmp = build_dir / "build.json.tmp"
    tmp.write_bytes(_json_bytes(meta))
    os.replace(tmp, build_dir / "build.json")
    return BuildResult(build=build_id, build_dir=build_dir, report=report, entry=entry, files=files)


def _box(ext, zlo, zhi):
    minx, miny, maxx, maxy = ext
    cx, cy, cz = (minx + maxx) / 2, (miny + maxy) / 2, (zlo + zhi) / 2
    hx, hy, hz = (maxx - minx) / 2, (maxy - miny) / 2, max((zhi - zlo) / 2, 1.0)
    return [round(v, 3) for v in (cx, cy, cz, hx, 0, 0, 0, hy, 0, 0, 0, hz)]


def write_report(repo_root: Path, result: BuildResult) -> Path:
    r = result.report
    out_dir = repo_root / "registers" / "reports" / r["region"]
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{r['build']}.json"
    report = dict(r)
    report["outputCount"] = len(result.files)
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    b = r["buildings"]
    dem = r["dem"]
    lines = [
        f"# 제작 결과 보고 — {r['region']} ({r['code']})",
        "",
        f"- 빌드: `{r['build']}` · 파이프라인 {r['pipelineVersion']} · 제작 지침 v{r['guideVersion']}",
        f"- 원자료 기준일: {r['referenceDate']} · 입력 해시: `{r['inputsHash'][:16]}…`",
        f"- 판정: **{r['verdict']}**",
        "",
        "## 사용한 자료",
        "",
        *[f"- `{name}` sha256 `{h[:12]}…`" for name, h in sorted(r["rawFiles"].items())],
        f"- 표고: {dem.get('method', ', '.join(dem['crs']) or '없음')} · 해상도 {dem['resolution_m']} m · 결측 표본 {dem['missingSamples']}",
        "",
        "## 산출 요약",
        "",
        f"- 건물 {b['inRegion']}동 (원자료에서 읽은 수 {b['read']}, 식별자 없음 {b['withoutIdInSource']})",
        f"- 높이 근거: 건축물대장 {b.get('heightRegister', 0)} · 대장 면적 대조 {b.get('heightRegisterAreaMatched', 0)}"
        f" · 브이월드 높이 {b['heightSource']} · 층수 기반 추정 {b['heightEstimatedFromFloors']} · 1층 가정 {b['heightAssumedOneFloor']}",
        f"- 사용 필드: {json.dumps(b['fieldsUsed'], ensure_ascii=False)}",
        f"- 도로: {json.dumps(r['roads'], ensure_ascii=False)}",
        f"- 하천: {json.dumps(r['water'], ensure_ascii=False)}",
        f"- 지표 피복: {json.dumps(r.get('landcover', {}), ensure_ascii=False)}",
        f"- 근경 타일 {r['tiles']['detail']}개 ({r['tiles']['tileSizeM']:g} m), 지형 칸 {r['tiles']['terrainCells']}개",
        "",
        "## 대조와 남은 추정",
        "",
        f"- 항공뷰 대조: {r['comparison']['aerial']}",
        f"- 거리뷰 대조: {r['comparison']['street']}",
        *[f"- 추정: {e}" for e in r["estimates"]],
        "",
    ]
    (out_dir / f"{r['build']}.md").write_text("\n".join(lines), encoding="utf-8")
    return json_path
