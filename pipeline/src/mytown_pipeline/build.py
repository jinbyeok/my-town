"""동 단위 기본 제작 (PR-04): 원자료 → 동 빌드. 여러 동 빌드를 묶는 릴리스 조립은 release.py.

산출물 (out = data/build/tiles):
  regions/<동>/<빌드>/tileset.json   3D Tiles 1.1, 동 원점 기준 m, z=정표고
  regions/<동>/<빌드>/far.glb         시 전체: 더 성긴 지형 + 아주 큰 건물
  regions/<동>/<빌드>/root.glb        원경: 성긴 지형 + 큰 건물
  regions/<동>/<빌드>/m<k>/<i>_<j>.glb 중간 단계: 근경 2^k × 2^k 묶음 (ADR-0012, i, j = 묶음 전역 번호)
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
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import shapely

from . import GUIDE_VERSION, PIPELINE_VERSION
from .buildings import (FACADE_ALGORITHM, FACADE_STYLES, BuildingReader, apply_forms, buildings_primitive,
                        footprints_union, keep_observed_facades)
from .busstops import SOURCE_ID as STOPS_SOURCE_ID, BusStops, BusStopSource, StopData, stop_assembly
from .config import Region
from .crs import HORIZONTAL, VERTICAL, to_local, xy5179_to_lonlat
from .facilities import TrafficLights, _Mesh, assembly
from .gltf import Material, Node, build_glb
from .groundtex import render_ground
from .landcover import landcover_from_vworld
from .lights import (SOURCE_ID as LIGHTS_SOURCE_ID, StreetLights, lamp_assembly, lens_primitive, merge_inventories,
                     pools_primitive)
from .linear import ROAD_WIDTH, STREAM_WIDTH, SurfaceBuilder, union_polygons
from .register import BuildingRegister, codes_of_buildings
from .registers import load_sources, source_entry
from .roadbed import Roadbed, RoadbedMesh
from .roads import MarkingMesh, RoadModel, drape
from .entrances import ENTRANCES_FILE, apply_entrances, load_entrances
from .drawings import apply_drawings, drawings_estimate, load_drawings
from .wallsigns import SIGNS_FILE, apply_signs, load_signs, signs_primitive
from .roofs import FORMS_FILE, load_forms
from .sitefeatures import SITE_FILE, load_site_features, zebra_lines
from .sources import Dem, fill_nan, load_vworld, sha256_file
from .surface import RoadDirections, SurfaceMarks
from .terrain import cell_centers, grid_axis, terrain_primitive
from .underground import OFFSET_DEPTH_M, OFFSET_MIN_WIDTH_M, OFFSET_WIDE_M, Underground, read_tunnel_heights
from .vworlddem import SOURCE_ID as DEM_SOURCE_ID

# 2: 시설 표 (ADR-0014), 3: 가로등·보안등 시설 종류와 주소 (ADR-0016), 4: 건물 외관 (ADR-0019),
# 5: 버스 정류소 시설 종류와 정류소번호 (ADR-0020), 6: 건물 지붕 형태 form (ADR-0023),
# 7: form 의 복도 쪽·색과 _FACADE 벽 종류 3(복도 띠) (ADR-0023),
# 8: 건물 정보 entrances(현관 문 위치)와 _FACADE 벽 종류 4(현관 상자) (ADR-0023), 같은 버전에 form 의 rear·balconyPiers,
#    _FACADE 벽 종류 5(계단실 기둥)·창 벽 넷째 값 2 이상(세대 벽기둥) (ADR-0023), 건물 정보 wallSigns 와 근경 wallSigns 노드
#    (ADR-0023)
# 9: 창 배열을 관찰한 건물만 _FACADE 창 벽 값(벽 종류 1·3·5, 세대 벽기둥)을 넣고, 나머지 건물 정보 facade 는 missing.
#    측벽 동 번호(_LABEL·sideLabel)는 넣지 않는다 (ADR-0024)
SCHEMA_VERSION = 9

# 노면표시 노드의 근거 (ADR-0011). 웹앱은 kind 로 노면표시를 알아보고(그림자·겹침 처리), 근거는 보고서와 같다.
MARKINGS_EXTRAS = {
    "kind": "roadMarkings",
    "basis": "estimated",
    "source": "vworld-2d:LT_L_N3A0020000",  # 제작 때 실제 레이어로 바뀐다
    "note": "수치지형도 도로중심선의 차로수·도로폭·분리대·일방통행과 규격 가정값으로 추정한 차선 (ADR-0011)",
}
SOURCE_MARKINGS_EXTRAS = {
    "kind": "roadMarkings",
    "basis": "source",
    "source": "vworld-2d:LT_L_B2SURFACELINEMARK,LT_C_B3SURFACEMARK",  # 제작 때 실제 레이어로 바뀐다
    "note": "정밀도로지도 노면선표시(차선·중앙선·정지선)와 횡단보도 면의 위치 그대로. 선 폭·점선 간격·횡단보도 줄무늬 폭은"
            " 규격 일반값으로 가정 (ADR-0013)",
}
# 가로등·보안등 (ADR-0016): 발광면과 밤 불빛 원판. 고를 수 있는 정보는 없고 웹앱이 켜고 끈다.
LAMPS_EXTRAS = {
    "kind": "lamps",
    "basis": "estimated",
    "source": LIGHTS_SOURCE_ID,
    "note": "가로등·보안등 등기구의 발광면 — 웹앱이 일몰 15분 전부터 일출 15분 뒤까지 밝힌다 (ADR-0016)",
}
POOLS_EXTRAS = {
    "kind": "lightPools",
    "basis": "estimated",
    "source": LIGHTS_SOURCE_ID,
    "note": "등 아래 지면에 빛이 닿는 범위 (반지름은 가정값) — 등이 켜져 있을 때만 보인다 (ADR-0016)",
}
# 건물 벽 글자 (ADR-0023): 글자 사각형과 글자 목록. 웹앱이 글꼴로 글자 그림을 그려 붙인다. 고를 수 있는 정보는 건물 쪽에 있다.
SIGNS_EXTRAS = {
    "kind": "wallSigns",
    "basis": "estimated",
    "source": "vworld-3d-lod4-viewer",  # 제작 때 보정 자료의 source 로 바뀐다
    "note": "관찰한 끝 벽 글자 — 자리·크기는 화면에서 잰 값, 글꼴·색은 비슷하게 고른 것 (ADR-0023)",
}
# 단지 출입구 횡단보도 (ADR-0023 보정): 관찰한 면에 규격 일반값 줄무늬. source 는 제작 때 보정 자료의 source 로 바뀐다
SITE_MARKINGS_EXTRAS = {
    "kind": "roadMarkings",
    "basis": "estimated",
    "source": "vworld-3d-lod4-viewer",
    "note": "단지 차량 출입구를 가로지르는 횡단보도 — 면은 화면에서 잰 위치, 줄무늬 폭·간격은 규격 일반값 (ADR-0023)",
}
BUMP_EXTRAS = {
    "kind": "roadMarkings",
    "basis": "estimated",
    "source": "vworld-2d:LT_C_C4SPEEDBUMP",
    "note": "정밀도로지도 과속방지턱 면의 위치·외곽 그대로. 높이(원호형)와 황색·백색 사선 도색은 규격 일반값으로 가정 (ADR-0013)",
}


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
_NOT_OUTPUT_CODE = {"__main__.py", "cli.py", "release.py", "survey.py", "trial.py"}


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


def _owned_crop(ext, step: float, owned: np.ndarray):
    """소유 칸을 감싸는 가장 작은 사각형(칸 경계에 맞춤)과 그 안의 소유 표시. 소유 칸이 없으면 (None, None).

    지면 그림은 이 사각형만 그린다(ADR-0012). 묶음·타일 전체를 그리면 동 경계 근처 타일은 대부분 이웃 동
    몫이라 보이지 않는 그림이 GPU 메모리를 차지한다.
    """
    rows = np.flatnonzero(owned.any(axis=1))
    if rows.size == 0:
        return None, None
    cols = np.flatnonzero(owned.any(axis=0))
    xs = grid_axis(ext[0], ext[2], step)
    ys = grid_axis(ext[1], ext[3], step)
    r0, r1, c0, c1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    crop = (float(xs[c0]), float(ys[r0]), float(xs[c1]), float(ys[r1]))
    return crop, owned[r0:r1, c0:c1]


def _texture_px(ext, m_per_px: float, max_px: int | None = None) -> tuple[int, int]:
    """범위를 m_per_px 로 그린 크기 (가로, 세로). max_px 를 넘으면 비율을 지켜 줄인다."""
    w = (ext[2] - ext[0]) / m_per_px
    h = (ext[3] - ext[1]) / m_per_px
    k = 1.0 if max_px is None else min(1.0, max_px / max(w, h))
    return max(1, int(round(w * k))), max(1, int(round(h * k)))


def choose_dem(raw_dir: Path, contour_dem, allow_missing_dem: bool):
    """표고 자료 고르기: 등고선(전국) → 동 폴더의 DEM 래스터 → (개발용) 평면."""
    dem_dir = raw_dir / "ngii-dem"
    raster = None
    if dem_dir.exists() and any(p.suffix.lower() in Dem.SUFFIXES for p in dem_dir.rglob("*")):
        raster = Dem.from_directory(dem_dir)
    if contour_dem is not None:
        contour_dem.reset_usage()  # 여러 동을 한 프로세스에서 만들어도 보고서가 동마다 같게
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
    lights=None,
    bus_stops=None,
) -> BuildResult:
    P = region.params
    T = P.tile_size_m
    raw_dir = region.raw_dir(raw_root)  # data/raw/<시도>/<시군구>/<구>/<동> (ADR-0025)
    if not raw_dir.exists() and (raw_root / region.id).is_dir():
        raise FileNotFoundError(f"{region.id}: 원자료가 예전 위치({raw_root / region.id})에 있습니다. "
                                "python -m mytown_pipeline migrate-raw 로 행정구역 단계 폴더로 옮겨 주세요.")
    vw = load_vworld(raw_dir)
    dem, raster = choose_dem(raw_dir, contour_dem, allow_missing_dem)
    dem_ok = not isinstance(dem, FlatDem)
    lock = getattr(contour_dem, "lock", None)
    if lock is not None:  # 등고선 잠금 (ADR-0018): 지형 메시 간격도 잠근 값이어야 지형 모양이 그대로다
        lock.check_terrain(P)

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
    # 브이월드 DEM 타일 (ADR-0032): 이 동 범위의 타일과 빈 칸 보정만 — 다른 동 타일이 늘어도 이 동은 그대로 (DR-05)
    dem_tiles = contour_dem.tiles_hash(
        (full_abs[0] - T, full_abs[1] - T, full_abs[2] + T, full_abs[3] + T)) if hasattr(contour_dem, "tiles_hash") else None
    if dem_tiles is not None:
        raw_hashes["vworld-dem/tiles"] = dem_tiles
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
    # 가로등·보안등 (ADR-0016): 이 동을 받은 자료만, 색인에서 타일 범위를 읽어 여러 대장이 함께 실은 같은 등을 하나로
    # 합친 뒤(경계 너머 짝도 보도록 범위 전체에서) 이 동에 속한 점만 남긴다. 입력 해시에는 그 점(합친 번호 포함)과
    # 받은 날만 넣는다 — 다른 동 자료를 더 받아도 이 동은 다시 만들지 않는다 (DR-05)
    lamp_records: dict = {}
    if lights is not None:
        lamp_records, _lamp_status, lamp_coverage = lights.read(full_abs, region_code)
        for ds, recs in lamp_records.items():
            recs, _ = merge_inventories(recs, P.light_inventory_merge_m)
            lamp_records[ds] = recs
            if recs:
                mine = own.owners(np.array([r.x - ox for r in recs]), np.array([r.y - oy for r in recs])) == region_code
                lamp_records[ds] = [r for r, m in zip(recs, mine) if m]
        raw_hashes.update(lights.hashes(lamp_records, lamp_coverage))
    # 버스 정류소 (ADR-0020): 이 동의 칸을 모두 받았을 때만. 이 동에 속한 점과 받은 범위·날만 입력 해시에 넣는다
    stop_data = bus_stops.read(region_code) if bus_stops is not None else StopData("missing")
    stop_records = stop_data.records
    if stop_records:
        mine = own.owners(np.array([r.x - ox for r in stop_records]), np.array([r.y - oy for r in stop_records]))
        stop_records = [r for r, o in zip(stop_records, mine) if o == region_code]
    raw_hashes.update(BusStopSource.hashes(stop_data, stop_records))
    # 지역 보정 자료 (ADR-0023): 관찰한 지붕 형태. 원자료와 따로 두고 제작 때마다 다시 적용한다
    forms = load_forms(region.directory)
    if forms is not None:
        raw_hashes[FORMS_FILE] = forms.file_hash
    # 단지 바닥 보정 (ADR-0023): 관찰한 단지 차로·주차장·화단 윤곽. 지면 그림에만 칠한다 (지형 높이는 그대로)
    sites = load_site_features(region.directory)
    if sites is not None:
        raw_hashes[SITE_FILE] = sites.file_hash
    # 건물 1층 현관 보정 (ADR-0023): 관찰한 현관 상자. 건물 메시에 붙이고 건물 정보 entrances 를 채운다
    entrances = load_entrances(region.directory)
    if entrances is not None:
        raw_hashes[ENTRANCES_FILE] = entrances.file_hash
    # 건물 벽 글자 보정 (ADR-0023): 관찰한 끝 벽 글자. 근경 타일에 글자 사각형을 넣고 건물 정보 wallSigns 를 채운다
    signs = load_signs(region.directory)
    if signs is not None:
        raw_hashes[SIGNS_FILE] = signs.file_hash
    # 도면 기반 건물 (ADR-0031): 환경영향평가서 등 공개 도면에서 읽은 모양. 원자료 건물을 바꾸거나 더한다
    drawings = load_drawings(region.directory)
    for ds in drawings:
        raw_hashes[ds.file] = ds.file_hash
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

    def sample_mid(x, y):
        # 중간 단계 묶음은 동 밖까지 넓다. 그리는 칸(소유 칸)의 정점은 근경 8 m 격자의 부분집합이라 근경에서 이미
        # 결측을 셌으므로, 여기서는 세지 않고 채우기만 한다.
        return fill_nan(dem.sample(np.asarray(x) + ox, np.asarray(y) + oy))[0]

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
    drawings_report = apply_drawings(buildings, drawings, origin, sample_local)
    if drawings:  # 지면 그림·시설 자리 판정에 쓰는 전체 건물도 같게
        gone = set(drawings_report["replaced"])
        all_buildings = [b for b in all_buildings if b.key not in gone] + [b for b in buildings if b.solid]
    forms_report = apply_forms(buildings, forms, origin)
    entrances_report = apply_entrances(buildings, entrances, origin, sample_local)
    signs_report = apply_signs(buildings, signs, origin, sample_local)
    keep_observed_facades(all_buildings)  # 창을 관찰한 건물만 창을 남긴다 (ADR-0024·0028). 이웃 동 건물 포함
    nearby = [b for b in all_buildings if b.footprint.intersects(near)]

    # 지하 도로 (ADR-0015): 터널·지하차도 안의 도로 자료는 지면에 그리지 않는다
    under = Underground(vw.layers.get("laneLinks", []), vw.layers.get("carriageway", []),
                        heights=read_tunnel_heights(raw_dir))
    centerline_role = "roadCenterlines" if vw.layers.get("roadCenterlines") else "roads"

    def tunnel_ground(x, y):
        """터널에서 벗어난 중심선 판정용 지형 (ADR-0022). 읽기만 하고, 타일 범위 밖(입력 해시에 든 블록 밖일 수 있음)은 모름."""
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        z = np.full(x.shape, np.nan)
        ok = (x >= full_abs[0]) & (x <= full_abs[2]) & (y >= full_abs[1]) & (y <= full_abs[3])
        if dem_ok and ok.any():
            z[ok] = dem.sample(x[ok], y[ok])
        return z

    centerlines = under.clip_centerlines(vw.layers.get(centerline_role, []), ground=tunnel_ground)
    surface_lines_all = vw.layers.get("surfaceLines", [])
    surface_lines = under.filter_linked(surface_lines_all, "surfaceLines", ("r_linkid", "l_linkid"))
    surface_marks = under.filter_linked(vw.layers.get("surfaceMarks", []), "surfaceMarks")
    speed_bumps = under.filter_linked(vw.layers.get("speedBumps", []), "speedBumps")
    light_feats = under.filter_linked(vw.layers.get("trafficLights", []), "trafficLights")
    # 도로 면: 정밀도로지도 차도구간(출처 면) + 그 밖은 중심선·도로폭 추정
    carriageway = union_polygons(under.filter_sections(vw.layers.get("carriageway", [])), loc)
    sidewalks = union_polygons(vw.layers.get("sidewalk", []), loc).intersection(near)
    roads_b = SurfaceBuilder(P.default_road_width_m, ROAD_WIDTH)
    roads_est = roads_b.build(centerlines, loc)
    roads = shapely.union_all([roads_est, carriageway]).intersection(near)
    # 노면 (ADR-0011): 도로폭 안을 차도(차로수 × 차로 폭)와 길가로 나누고, 차선을 추정해 지형 위 메시로 만든다
    road_model = RoadModel(P).read(centerlines, loc)
    road_surf = road_model.surfaces()
    carriage = shapely.union_all([road_surf["carriageway"], carriageway]).intersection(near)
    water_b = SurfaceBuilder(P.default_stream_width_m, STREAM_WIDTH)
    water_all = water_b.build(vw.layers.get("water", []), loc)
    water = water_all.intersection(near)
    # 도로면 끼워 넣기 (ADR-0033): 표고 자료에서 읽은 노면 높이로 도로가 지나는 지형 칸만 다시 나눈다
    bed, bed_meshes = None, {}  # 지형 칸 간격 → 도로 칸 삼각형
    if P.roadbed and dem_ok:
        bed = Roadbed(road_model.roads, P, sample_pad, inside.buffer(3 * P.terrain_step_m + 50), water_all)
        bed_meshes[P.terrain_step_m] = RoadbedMesh(bed, P.terrain_step_m, sample_mid)
        for step in P.mid_terrain_steps_m[:P.roadbed_mid_steps]:
            bed_meshes[step] = RoadbedMesh(bed, step, sample_mid, P.roadbed_mid_min_lanes)
    near_bed = bed_meshes.get(P.terrain_step_m)
    # 정밀도로지도 노면 (ADR-0013): 출처 차선·정지선·횡단보도·과속방지턱. 출처 차선이 있는 곳은 추정 차선을 긋지 않는다
    surf = SurfaceMarks(P)
    directions = RoadDirections([r.coords for r in road_model.roads], P.road_direction_max_m)
    covered = surf.coverage(surface_lines_all, loc)  # 지하 선 포함: 지하 구간에 추정 차선을 대신 긋지 않게
    marks = MarkingMesh(road_model.markings(exclude=water_all, covered=covered), P, sample_pad, near_bed)
    src_marks = MarkingMesh(surf.lines(surface_lines, loc, exclude=water_all)
                            + surf.crosswalks(surface_marks, loc, directions), P, sample_pad, near_bed)
    bump_marks = MarkingMesh(surf.bumps(speed_bumps, loc, directions), P, sample_pad, near_bed)
    site_cw = sites.crosswalks(origin) if sites is not None else []
    site_marks = MarkingMesh([(np.asarray(seg.coords, dtype=np.float64), "white", P.crosswalk_stripe_m)
                              for poly in site_cw for seg in zebra_lines(poly, P.crosswalk_stripe_m, P.crosswalk_gap_m)],
                             P, sample_pad, near_bed)
    site_marks_extras = {**SITE_MARKINGS_EXTRAS, **({"source": sites.source} if sites is not None else {})}
    markings_extras = {**MARKINGS_EXTRAS, "source": "vworld-2d:" + vw.layer_ids.get(centerline_role, "?")}
    surface_layers = {role: vw.layer_ids[role] for role in ("surfaceLines", "surfaceMarks", "speedBumps")
                      if vw.layer_ids.get(role)}
    src_ids = [surface_layers[r] for r in ("surfaceLines", "surfaceMarks") if r in surface_layers]
    source_extras = {**SOURCE_MARKINGS_EXTRAS, "source": "vworld-2d:" + ",".join(src_ids)}
    decals = []  # (노드 이름, 메시, extras, 이 동 소유, 타일 번호) — 근경 타일에만 넣는다
    for name, mesh, extras in (("road-markings", marks, markings_extras),
                               ("road-markings-source", src_marks, source_extras),
                               ("speed-bumps", bump_marks, BUMP_EXTRAS),
                               ("site-markings", site_marks, site_marks_extras)):
        mcx, mcy = mesh.cell_centers()
        decals.append((name, mesh, extras, own.owners(mcx, mcy) == region_code, mesh.tile_of(T, origin)))
    decal_quads = {name: 0 for name, *_ in decals}
    # 도로 시설물 (ADR-0014): 신호등. 지주(지주가 없으면 신호등) 점이 이 동에 속하는 묶음만, 그 점이 든 근경 타일에 넣는다
    signals = TrafficLights(P).read(light_feats, vw.layers.get("posts", []),
                                    vw.layers.get("laneLinks", []), surface_marks, loc, directions)
    fac_by_tile: dict[tuple[int, int], list] = {}
    fac_groups = signals.groups()
    if fac_groups:
        anchors = np.array([g[0] for g in fac_groups])
        fac_owned = own.owners(anchors[:, 0], anchors[:, 1]) == region_code
        fac_tiles = np.floor((anchors + np.array(origin)) / T).astype(np.int64)
        for k, grp in enumerate(fac_groups):
            if fac_owned[k]:
                fac_by_tile.setdefault((int(fac_tiles[k, 0]), int(fac_tiles[k, 1])), []).append(grp)
    fac_in_region = Counter()
    has_lanes = any(r.lanes > 0 for r in road_model.roads)
    footprints = footprints_union(nearby)
    # 가로등·보안등 (ADR-0016): 좌표 검사를 통과한 자료의, 이 동에 속한 점만. 그 점이 든 근경 타일에 넣는다
    street = StreetLights(P).read(
        lamp_records, origin, lambda x, y: own.owners(x, y) == region_code,
        [shapely.LineString(r.coords) for r in road_model.roads if len(r.coords) >= 2], footprints, carriage, directions,
        water_all)
    lamp_by_tile: dict[tuple[int, int], list] = {}
    if street.lamps:
        lamp_tiles = np.floor((np.array([l.xy for l in street.lamps]) + np.array(origin)) / T).astype(np.int64)
        for k, lamp in enumerate(street.lamps):
            lamp_by_tile.setdefault((int(lamp_tiles[k, 0]), int(lamp_tiles[k, 1])), []).append(lamp)
    lamp_in_region = Counter()
    # 버스 정류소 (ADR-0020): 좌표 검사를 통과한 동의, 건물 안·하천 위가 아닌 점. 그 점이 든 근경 타일에 넣는다
    stops = BusStops(P).read(
        stop_records, origin, [shapely.LineString(r.coords) for r in road_model.roads if len(r.coords) >= 2],
        footprints, carriage, directions, water_all)
    stop_by_tile: dict[tuple[int, int], list] = {}
    if stops.stops:
        stop_tiles = np.floor((np.array([s.xy for s in stops.stops]) + np.array(origin)) / T).astype(np.int64)
        for k, stop in enumerate(stops.stops):
            stop_by_tile.setdefault((int(stop_tiles[k, 0]), int(stop_tiles[k, 1])), []).append(stop)
    stops_in_region = 0
    boundaries = shapely.union_all([g.boundary for g in dong_polys.values()]).intersection(area)

    build_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    terrain_mat, building_mat, marking_mat, facility_mat, lamp_mat, pool_mat, sign_mat = 0, 1, 2, 3, 4, 5, 6

    def materials(tex: bytes) -> list[Material]:
        # 'lamps'(발광면)·'light-pools'(밤 불빛)는 웹앱이 이름으로 찾아 켜고 끈다 (ADR-0016)
        return [Material("ground", texture_png=tex), Material("buildings", roughness=0.9),
                Material("road-markings", roughness=0.75), Material("facilities", roughness=0.6),
                Material("lamps", roughness=0.5), Material("light-pools"), Material("wall-signs", roughness=0.9)]

    lc_local = {cls: loc(g).intersection(near) for cls, g in lc.classes.items()} if lc is not None else {}
    lc_local = {cls: g for cls, g in lc_local.items() if not g.is_empty}
    site_layer = sites.local(origin) if sites is not None else []
    ground_layers = {"landcover": lc_local, "site": site_layer, "roads": roads, "carriageway": carriage,
                     "siteOverRoad": sites.over_road(origin) if sites is not None else [],
                     "median": road_surf["median"].intersection(near), "unpaved": road_surf["unpaved"].intersection(near),
                     "sidewalks": sidewalks, "water": water, "footprints": footprints, "boundaries": boundaries}
    marking_quads = 0

    def ground_z(x, y) -> float:
        """근경 지형 메시 위 높이 (시설물을 세울 자리). 결측은 채우고 세지 않는다."""
        return float(ground_many([x], [y])[0])

    def ground_many(x, y) -> np.ndarray:
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        return (near_bed.drape(x, y, sample_mid) if near_bed is not None else drape(x, y, P.terrain_step_m, sample_mid))[0]

    def owned_cells(ext, step):
        cx, cy = cell_centers(ext, step)
        return (own.owners(cx, cy) == region_code).reshape(cx.shape)

    def ground(ext, step, m_per_px, sample, max_px=None, roadbed=None):
        """이 동 소유 칸의 지형과 지면 그림. 그림은 소유 칸을 감싸는 사각형만 m_per_px 로 그린다.

        잘라 낸 사각형도 같은 전역 칸 경계 위에 있으므로 지형 정점은 자르지 않았을 때와 같다.
        """
        crop, owned = _owned_crop(ext, step, owned_cells(ext, step))
        if crop is None:
            return None, {"zmin": math.inf, "zmax": -math.inf, "vertices": 0, "cells": 0}, None
        if roadbed is None:
            terr, st = terrain_primitive(crop, step, sample, terrain_mat, owned=owned, sample_pad=sample_pad)
        else:  # 도로가 지나는 칸은 도로면을 끼워 넣은 삼각형으로 (ADR-0033)
            cx, cy = cell_centers(crop, step)
            terr, st = terrain_primitive(crop, step, sample, terrain_mat, owned=owned & ~roadbed.is_road_cell(cx, cy),
                                         sample_pad=sample_pad)
            terr, st = roadbed.merge(terr, st, crop, cx, cy, owned, terrain_mat)
        tex = render_ground(crop, _texture_px(crop, m_per_px, max_px), ground_layers, origin)
        return terr, st, tex

    level: dict[tuple[int, int], dict] = {}  # 근경 타일 (전역 번호 → tileset 항목)
    members: dict[tuple[int, int], list] = {}  # 근경 타일에 넣은 건물 (중간 단계가 같은 건물을 쓴다)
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
            terr, st, tex = ground(ext, P.terrain_step_m, P.texture_m_per_px, sample_local, roadbed=near_bed)
            fg = fac_by_tile.get((i, j), [])
            lg = lamp_by_tile.get((i, j), [])
            sg = stop_by_tile.get((i, j), [])
            if terr is None and not tb and not fg and not lg and not sg:
                continue
            nodes = []
            if terr is not None:
                nodes.append(Node("terrain", [terr]))
                cells_total += st["cells"]
            for name, mesh, extras, owned_q, tile_q in decals:
                sel = owned_q & (tile_q[:, 0] == i) & (tile_q[:, 1] == j)
                mp = mesh.primitive(sel, marking_mat)
                if mp is not None:
                    nodes.append(Node(name, [mp], extras=extras))
                    decal_quads[name] += int(sel.sum())
            marking_quads = decal_quads["road-markings"]
            bp = buildings_primitive(tb, building_mat)
            if bp is not None:
                nodes.append(Node("buildings", [bp], extras={
                    "kind": "buildings", "schemaVersion": SCHEMA_VERSION, "features": [b.info for b in tb]}))
            sp = signs_primitive(tb, sign_mat)  # 벽 글자는 근경에만 (중간 단계는 건물 외곽을 단순화해 벽이 옮겨진다)
            if sp is not None:
                nodes.append(Node("wall-signs", [sp[0]], extras={**SIGNS_EXTRAS, "source": signs.source, "signs": sp[1]}))
            fac_top = []
            if fg or lg or sg:
                fmesh = _Mesh()
                feats = [s for _, _, sigs in fg for s in sigs]
                fids = {s.id: n for n, s in enumerate(feats)}
                fac_top = [assembly(fmesh, post, sigs, fids, ground_z) for _, post, sigs in fg]
                infos = [signals.info(s) for s in feats]
                lens = _Mesh()
                for lamp in lg:  # 신호등 다음에 가로등·보안등 (종류, 번호 순)
                    fac_top.append(lamp_assembly(fmesh, lens, lamp, len(infos), ground_z))
                    infos.append(street.info(lamp))
                for stop in sg:  # 그다음 버스 정류소 (정류소 ID 순)
                    fac_top.append(stop_assembly(fmesh, stop, len(infos), ground_z))
                    infos.append(stops.info(stop))
                nodes.append(Node("facilities", [fmesh.primitive(facility_mat, len(infos))], extras={
                    "kind": "facilities", "schemaVersion": SCHEMA_VERSION, "features": infos}))
                lp = lens_primitive(lens, lamp_mat)
                if lp is not None:
                    nodes.append(Node("lamps", [lp], extras=LAMPS_EXTRAS))
                pp = pools_primitive(lg, ground_many, pool_mat)
                if pp is not None:
                    nodes.append(Node("light-pools", [pp], extras=POOLS_EXTRAS))
                fac_in_region.update(s.style for s in feats)
                lamp_in_region.update(l.kind.kind for l in lg)
                stops_in_region += len(sg)
            glb = build_glb(nodes, materials(tex))
            name = f"t/{i}_{j}.glb"
            _write(build_dir / name, glb, files, build_dir)
            zlo = min([st["zmin"]] + [b.base_z for b in tb]) - 1.0
            zhi = max([st["zmax"]] + [b.top_z for b in tb] + fac_top) + 1.0
            zmin_all, zmax_all = min(zmin_all, zlo), max(zmax_all, zhi)
            level[(i, j)] = {
                "boundingVolume": {"box": _box(_solid_extent(ext, tb), zlo, zhi)},
                "geometricError": 0,
                "content": {"uri": name},
            }
            members[(i, j)] = tb
            tile_count += 1

    # 중간 단계 (ADR-0012): 근경 2×2 → 1 km, 다시 2×2 → 2 km 묶음. 동 전체 원경 아래에 근경을 바로 두면
    # 동 일부만 봐도 그 동 근경을 모두 받아야 바꿔 그릴 수 있어서, 기준 위치 가까이만 상세하게 할 수 없다.
    mid_tiles = 0
    mid_specs = zip(P.mid_terrain_steps_m, P.mid_texture_m_per_px, P.mid_min_building_area_m2, P.mid_simplify_m)
    for k, (step, m_per_px, min_area, simplify) in enumerate(mid_specs, start=1):
        size = T * 2 ** k
        groups: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for key in sorted(level):
            groups.setdefault((key[0] // 2, key[1] // 2), []).append(key)
        upper: dict[tuple[int, int], dict] = {}
        upper_members: dict[tuple[int, int], list] = {}
        for (bi, bj), keys in sorted(groups.items()):
            ext = (bi * size - ox, bj * size - oy, (bi + 1) * size - ox, (bj + 1) * size - oy)
            tb = sorted((b for key in keys for b in members[key]), key=lambda b: b.key)
            terr, st, tex = ground(ext, step, m_per_px, sample_mid, roadbed=bed_meshes.get(step) if k <= P.roadbed_mid_steps else None)
            nodes = [Node("terrain", [terr])] if terr is not None else []
            shown = [b for b in tb if b.footprint.area >= min_area]
            bp = buildings_primitive(shown, building_mat, simplify=simplify)
            if bp is not None:
                nodes.append(Node("buildings", [bp], extras={
                    "kind": "buildings", "schemaVersion": SCHEMA_VERSION, "features": [b.info for b in shown]}))
            name = f"m{k}/{bi}_{bj}.glb"
            _write(build_dir / name, build_glb(nodes, materials(tex)), files, build_dir)
            kids = [level[key] for key in keys]
            zs = [_box_z(c["boundingVolume"]["box"]) for c in kids]
            zlo = min([z[0] for z in zs] + ([st["zmin"] - 1.0] if terr is not None else []))
            zhi = max([z[1] for z in zs] + ([st["zmax"] + 1.0] if terr is not None else []))
            upper[(bi, bj)] = {
                "boundingVolume": {"box": _box(_solid_extent(ext, tb), zlo, zhi)},
                "geometricError": m_per_px * P.lod_error_per_m_per_px,
                "refine": "REPLACE",
                "content": {"uri": name},
                "children": kids,
            }
            upper_members[(bi, bj)] = tb
            mid_tiles += 1
        level, members = upper, upper_members
    children = [level[key] for key in sorted(level)]

    # 원경 루트: 성긴 지형(같은 소유 규칙) + 큰 건물(단순화)
    big = [b for b in buildings if b.footprint.area >= P.root_min_building_area_m2]
    terr, st, tex = ground(full, P.root_terrain_step_m, P.root_texture_m_per_px, sample_local, P.root_texture_px)
    nodes = [Node("terrain", [terr])] if terr is not None else []
    bp = buildings_primitive(big, building_mat, simplify=1.5, facade=False)  # 창은 원경에서 보이지 않는다 (ADR-0019)
    if bp is not None:
        nodes.append(Node("buildings", [bp], extras={
            "kind": "buildings", "schemaVersion": SCHEMA_VERSION, "features": [b.info for b in big]}))
    _write(build_dir / "root.glb", build_glb(nodes, materials(tex)), files, build_dir)
    if terr is not None:
        zmin_all = min(zmin_all, st["zmin"] - 1.0)
        zmax_all = max(zmax_all, st["zmax"] + 1.0)

    # 시 전체를 볼 때 쓰는 가장 먼 단계: 더 성긴 지형 + 아주 큰 건물만 (건물 정보 없음 → 가볍게)
    far_b = [b for b in buildings if b.footprint.area >= P.far_min_building_area_m2]
    terr, st, tex = ground(full, P.far_terrain_step_m, P.far_texture_m_per_px, sample_local, P.root_texture_px // 2)
    nodes = [Node("terrain", [terr])] if terr is not None else []
    bp = buildings_primitive(far_b, building_mat, simplify=P.far_simplify_m, facade=False)
    if bp is not None:
        bp.feature_ids = None
        nodes.append(Node("buildings-far", [bp]))
    _write(build_dir / "far.glb", build_glb(nodes, materials(tex)), files, build_dir)
    if terr is not None:
        zmin_all = min(zmin_all, st["zmin"] - 1.0)
        zmax_all = max(zmax_all, st["zmax"] + 1.0)
    if not math.isfinite(zmin_all):
        zmin_all, zmax_all = 0.0, 1.0

    # 묶음은 전역 격자에 맞춰 동 범위 밖으로 나갈 수 있으므로 상자는 둘을 모두 감싼다 (자식이 부모 안에 들어가게)
    bv_ext = list(full)
    for c in children:
        cx, cy, _, hx, _, _, _, hy, *_ = c["boundingVolume"]["box"]
        bv_ext = [min(bv_ext[0], cx - hx), min(bv_ext[1], cy - hy), max(bv_ext[2], cx + hx), max(bv_ext[3], cy + hy)]
    for c in children:
        zlo, zhi = _box_z(c["boundingVolume"]["box"])
        zmin_all, zmax_all = min(zmin_all, zlo), max(zmax_all, zhi)
    bv = {"box": _box(tuple(bv_ext), zmin_all, zmax_all)}
    tileset = {
        "asset": {"version": "1.1", "generator": f"mytown-pipeline {PIPELINE_VERSION}"},
        "geometricError": 512,
        "root": {
            "boundingVolume": bv,
            "geometricError": P.far_texture_m_per_px * P.lod_error_per_m_per_px,
            "refine": "REPLACE",
            "content": {"uri": "far.glb"},
            "children": [{
                "boundingVolume": bv,
                "geometricError": P.root_texture_m_per_px * P.lod_error_per_m_per_px,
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
    if dem_tiles is not None and DEM_SOURCE_ID in reg:
        sources.append(source_entry(reg[DEM_SOURCE_ID], contour_dem.manifest.get("fetchedAt")))
    if raster is not None and (contour_dem is None or contour_dem.fallback_blocks):
        sources.append(source_entry(reg["ngii-dem"], None))
    if lc_local and lc.source == "me-landcover" and "me-landcover" in reg:
        sources.append(source_entry(reg["me-landcover"], None))
    height_kinds = {k: 0 for k in ("register", "register-estimated", "source", "floors", "assumed")}
    for b in buildings:
        height_kinds[b.height_kind] = height_kinds.get(b.height_kind, 0) + 1
    if height_kinds["register"] + height_kinds["register-estimated"] and "molit-building-register" in reg:
        sources.append(source_entry(reg["molit-building-register"], None))
    lights_report = lights.report(region_code) if lights is not None else {}
    if street.lamps and LIGHTS_SOURCE_ID in reg:
        used = {l.kind.dataset for l in street.lamps}
        fetched = sorted(str(v["fetchedOn"]) for k, v in lights_report.items() if k in used and v.get("fetchedOn"))
        sources.append(source_entry(reg[LIGHTS_SOURCE_ID], fetched[-1] if fetched else None))
    unknown = sorted({ds.source for ds in drawings} - set(reg))
    if unknown:
        raise ValueError(f"도면의 자료가 자료 대장(registers/data-sources.yaml)에 없음: {unknown}")
    for sid in sorted({ds.source for ds in drawings}):
        sources.append(source_entry(reg[sid], max(ds.observed_at for ds in drawings if ds.source == sid)))
    if stops.stops and STOPS_SOURCE_ID in reg:
        sources.append(source_entry(reg[STOPS_SOURCE_ID], stop_data.fetched_on))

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
    ]
    if has_lanes:
        estimates.append(
            f"차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 {P.lane_width_m:g}·{P.arterial_lane_width_m:g} m"
            f"(+분리대 {P.median_width_m:g} m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음")
    if marking_quads:
        estimates.append(
            "차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 "
            f"{P.lane_dash_m:g} m/{P.lane_gap_m:g} m) 위치를 추정, 교차로는 만나는 도로 폭 + {P.junction_margin_m:g} m 비움"
            " — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는"
            " 긋지 않음")
    if decal_quads["road-markings-source"]:
        estimates.append(
            f"노면표시(정밀도로지도): 위치는 출처 도형, 선 폭 {P.marking_line_width_m:g} m·정지선 {P.stop_line_width_m:g} m·"
            f"점선 {P.lane_dash_m:g} m/{P.lane_gap_m:g} m·횡단보도 줄무늬 {P.crosswalk_stripe_m:g} m/{P.crosswalk_gap_m:g} m는"
            " 규격 일반값으로 가정. 화살표·노면 문자는 원자료가 바깥 사각형뿐이라 그리지 않음")
    if decal_quads["speed-bumps"]:
        estimates.append(
            f"과속방지턱: 위치·외곽은 출처 도형, 높이 {P.speed_bump_height_m * 100:g} cm 원호형과 황색·백색 사선 도색은 가정")
    # 정밀도로지도 높이값과 이 지도 지형의 차 (지주 밑동). 크면 지형(등고선 보간)이나 높이 기준이 다르다는 뜻이다
    post_dz = sorted(round(p.z - ground_z(*p.xy), 2) for xy, p, _ in fac_groups
                     if p is not None and p.z is not None and own.owners([xy[0]], [xy[1]])[0] == region_code)
    if fac_in_region:
        estimates.append(
            "신호등: 위치·지주는 정밀도로지도, 높이는 신호등과 지주 높이값의 차(없으면 성남시 중앙값 가정), 바라보는 쪽은"
            " 제어하는 주행경로링크의 반대 방향(보행 신호등은 가까운 횡단보도 쪽), 지주·가로대·등기구 모양과 치수는 규격 일반"
            " 형태로 가정. 유형 코드의 뜻은 코드표 확인 전 — 유형 11을 보행 신호등, 나머지를 차량 신호등으로 봄. 지주 ID가 없는"
            " 신호등은 구조물 자료가 없어 등기구만 그림")
    if lamp_in_region:
        estimates.append(
            "가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장"
            f"(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 {P.light_inventory_merge_m:g} m"
            " 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이"
            f" {P.streetlight_height_m:g}·{P.securitylight_height_m:g} m와 팔 {P.streetlight_arm_m:g}·{P.securitylight_arm_m:g} m,"
            " 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름"
            f" {P.streetlight_pool_m:g}·{P.securitylight_pool_m:g} m)은 빛이 닿는 범위를 가정해 그림")
    wet = sum(v for k, v in street.counts.items() if k.endswith(":onWaterBridgeNotDrawn"))
    if wet:
        estimates.append(f"가로등·보안등: 하천 위(다리 위)에 찍힌 {wet}개는 다리 상판을 아직 그리지 않아(ADR-0019 보류) 놓지 않음")
    for k, c in sorted(street.checks.items()):
        if not c.get("passed"):
            estimates.append(f"{'가로등' if k == 'streetlights' else '보안등'}: 좌표 검사를 통과하지 못해 이 동에는 놓지 않음 — {c['reason']}")
    if stops_in_region:
        estimates.append(
            "버스 정류소: 위치·이름·정류소번호·중앙차로 여부는 경기버스정보 정류소 조회 그대로(좌표 검사 통과 자료만, 건물 안과"
            f" 하천 위에 찍힌 점은 뺌). 지주형 표지(높이 {P.busstop_sign_height_m:g} m)·표지판·노선 안내판의 모양과 치수는 가정"
            " — 지도에서 알아보기 쉽게 일반 치수보다 조금 크게 그리고 표지판에 버스 그림(지도 기호, 실제 도안 아님)을 넣음."
            f" 보는 쪽은 {P.busstop_road_max_m:g} m 안의 가장 가까운 차도 면 쪽으로 추정. 쉘터(승차대)·의자는"
            " 시설 형태 자료가 없어 그리지 않음 (ADR-0020)")
    if stops.check and not stops.check.get("passed"):
        estimates.append(f"버스 정류소: 좌표 검사를 통과하지 못해 이 동에는 놓지 않음 — {stops.check['reason']}")
    elif stop_data.status not in ("ready", "missing", "notFetched") and stop_data.note:
        estimates.append(f"버스 정류소: 받은 자료를 쓰지 못해 이 동에는 놓지 않음 — {stop_data.note}")
    if under:
        estimates.append(
            "지하 도로: 정밀도로지도 도로 유형 2·4를 터널·지하차도로 보고(코드표 확인 전, 높이값을 지형과 비교해 정함) 그 안의"
            " 차선·노면표시·신호등·차도구간 면은 그리지 않음. 도로중심선은 터널 범위 안에서 터널과 나란한 부분만 지움 —"
            " 지하차도 위의 중심선은 지상 도로와 구분할 수 없어 그대로 둠. 터널에서 벗어난 중심선은 지운 터널 구간에 이어지고"
            f" 터널 링크 {OFFSET_WIDE_M:g} m 안에서 나란하며 그 자리 지형이 터널보다 {OFFSET_DEPTH_M:g} m 넘게 높은 부분만"
            f" (폭 {OFFSET_MIN_WIDTH_M:g} m 미만 길은 빼고)"
            " 더 지움(판단, ADR-0022) — 터널 입구 근처의 벗어난 구간은 남을 수 있음")
    estimates += [
        "하천 면: 하천망 선 + 기본 폭으로 추정",
        f"건물 높이: 층수 기반 추정 {est_floors}동, 1층 가정 {height_kinds['assumed']}동",
    ]
    if height_kinds["register-estimated"]:
        estimates.append(f"건물 높이: 건축물대장 건물과 도형을 같은 필지(또는 도로명주소)의 건축면적 대조로 이음 {height_kinds['register-estimated']}동")
    facade_kinds = {k: 0 for k in ("none", *FACADE_STYLES)}
    for b in buildings:
        facade_kinds[b.facade.style if b.facade is not None else "none"] += 1
    if len(buildings) > facade_kinds["none"]:
        estimates.append(
            f"건물 창 배열: 지역 보정 자료로 창을 관찰한 {len(buildings) - facade_kinds['none']}동만 창을 그림."
            " 공동주택의 창은 관찰한 두 면(앞·뒤)에만 그리고 끝 벽은 민 벽 (ADR-0027)."
            " 층고(높이 ÷ 층수)·양식(주용도)·창 간격(공동주택은 대장 세대수)은 추정 (ADR-0019·0023)."
            f" 관찰하지 않은 {facade_kinds['none']}동은 창 없는 민 벽 (ADR-0024)")
    if drawings_report["available"]:
        estimates.append(drawings_estimate(drawings_report))
    if forms_report.get("available"):
        sloped = sum(v for k, v in forms_report["applied"].items() if k != "flat")
        estimates.append(
            f"건물 지붕: 지역 보정 자료({forms_report['file']}, 관찰 {forms_report['observedAt']})의 지붕 형태를"
            f" {sum(forms_report['applied'].values())}동에 적용, 경사 지붕 {sloped}동 — 관찰로 정한 형태이고 처마·경사 폭을"
            " 재지 못한 곳은 기본 기울기로 추정, 모양은 도형의 최소 외접 사각형 기준 (ADR-0023). 나머지 건물은 평지붕")
        looks = forms_report.get("appearance") or {}
        if looks.get("corridor") or looks.get("colors"):
            estimates.append(
                f"건물 외관: 같은 보정 자료의 관찰로 복도식 {looks.get('corridor', 0)}동은 복도 쪽 긴 벽을 층마다 복도 띠로,"
                f" {looks.get('colors', 0)}동은 관찰한 외벽·지붕 색으로 그림 (ADR-0023) — 색은 눈으로 고른 대표색")
        if looks.get("rear") or looks.get("piers"):
            estimates.append(
                f"건물 창 배열 보정: 같은 보정 자료의 관찰로 계단식 {looks.get('rear', 0)}동은 뒷면을 작은 창으로,"
                f" {looks.get('piers', 0)}동은 발코니 면을 대장 세대수로 계산한 세대 폭마다 벽기둥으로 나눠 그림. 관찰한 현관 위에는"
                " 계단실 기둥(층마다 작은 창)을 그림 (ADR-0023) — 칸 수·벽기둥 폭·창 모양은 추정")
        if looks.get("faces") or looks.get("facesWithoutFacade"):
            missed = looks.get("facesWithoutFacade") or []
            estimates.append(
                f"건물 창 면 보정: 같은 보정 자료의 관찰로 아파트가 아닌 {looks.get('faces', 0)}동은 창이 보이는 면(여덟 갈래 방위)"
                "에만 창을 그리고 나머지 면은 민 벽. 관찰한 양식·1층 상점 유리면이 있으면 그것, 없으면 주용도 기준 (ADR-0028)"
                " — 면 전체를 양식의 보통 칸으로 채우므로 창 모양·칸 수·층마다의 배열은 추정"
                + (f". 층수 근거가 없거나 창을 그리지 않는 용도라 창을 그리지 못한 {len(missed)}동은 보고서 참고" if missed else ""))
        vd = forms_report.get("voids")
        if vd and vd.get("applied"):
            estimates.append(
                f"건물 뚫린 마당: 같은 보정 자료의 관찰로 {vd['applied']}동의 도형에서 지붕 없는 마당(경기장 그라운드·중정)"
                f" {vd['areaM2']:g} m²를 뺌 (ADR-0023) — 원자료 도형이 관람석 바깥선까지 한 덩이라 상자로 서던 것. 마당 윤곽은"
                " 화면에서 잰 추정")
    if entrances_report.get("available"):
        er = entrances_report
        estimates.append(
            f"건물 현관: 지역 보정 자료({er['file']}, 관찰 {er['observedAt']})의 1층 현관 상자 {er['drawn']}곳을 그림 — 자리는"
            " 2D 일반 지도, 있음·상자 높이는 3D 모형 화면에서 확인·잼. 출입문은 상자 바깥 면 가운데로 추정한 위치·크기"
            " (ADR-0023)" + (f". 벽에 붙지 않아 그리지 않은 {len(er['skipped'])}곳은 보고서 참고" if er["skipped"] else ""))
    if signs_report.get("available"):
        gr = signs_report
        estimates.append(
            f"건물 벽 글자: 지역 보정 자료({gr['file']}, 관찰 {gr['observedAt']})의 끝 벽 글자 {gr['drawn']}개를 근경에 그림 — 글자는"
            " 3D 모형 화면에서 읽고 자리·높이·크기는 짚은 점으로 잼. 글꼴·색은 비슷하게 고른 것, 상표 그림·무늬는 그리지 않음."
            f" 이 글자가 있는 {gr['autoLabelsReplaced']}동은 측벽 자동 동 번호를 쓰지 않음 (ADR-0023)"
            + (f". 벽에 맞지 않아 그리지 않은 {len(gr['skipped'])}개는 보고서 참고" if gr["skipped"] else ""))
    if sites is not None:
        sr = sites.report()
        estimates.append(
            f"대지 바닥: 지역 보정 자료({sr['file']}, 관찰 {sr['observedAt']})의 대지(단지·학교·공원·운동장 등)"
            f" {len(sr['sites'])}곳 윤곽 {sr['features']}개를 지면 그림에 칠함 — 면은 2D 일반 지도 연석선의 중심이나 화면에서"
            " 짚은 모서리, 세부는 영상에서 잰 위치라 약 0.5 m 어긋날 수 있고, 주차 칸 선은 칸 너비로 나눈 추정, 색은 눈으로"
            " 고른 대표색 (ADR-0023). 지형 높이는 바꾸지 않음"
            + (f". 차량 출입구 {sr['byClass'].get('entrance', 0)}곳은 공공 도로 길가·보도 위로 단지 차로를 차도까지 잇고,"
               f" 출입구 횡단보도 {sr['byClass'].get('crosswalk', 0)}곳은 화면에서 잰 면에 규격 일반값 줄무늬"
               f"({P.crosswalk_stripe_m:g} m/{P.crosswalk_gap_m:g} m)를 그음" if sr["byClass"].get("entrance") else "")
            + (". 놀이터·운동장·트랙·체육 코트 바닥은 관찰한 자리에 대표색으로 칠함 — 트랙·필드 크기는 화면에서 잰 중심·방향에"
               " 경기장 규격 일반값을 맞춘 것" if any(sr["byClass"].get(c) for c in ("playground", "field", "track", "court"))
               else ""))
    if dem_tiles is not None:
        estimates.append("지형: 브이월드 DEM 15레벨(약 1.5 × 1.9 m)을 8 m 격자로 읽음 — 옹벽·턱은 8 m 폭 비탈로 나타남. 15레벨 자료가"
                         " 없는 칸은 등고선 보간 지형에 둘레 높이를 맞춰 이은 추정 (ADR-0032)")
    elif contour_dem is not None:
        estimates.append("지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평")
        rh = dem_desc.get("roadHeights")
        if rh and rh.get("blocksWithRoads"):
            estimates.append(
                "지형: 정밀도로지도 일반도로(주행경로링크 유형 1) 높이값에 맞추고 그 도로에서"
                f" {rh['releaseM']:g} m 안의 등고선은 쓰지 않음 (ADR-0017) — 정밀도로지도가 없는 생활도로·단지 안과"
                " 교량·고가 아래, 터널·지하차도 위는 등고선 보간 그대로. 도로 옆 옹벽·절토면은 경사면으로 이어짐")
    if bed is not None:
        bc = bed.report()["counts"]
        estimates.append(
            f"도로면: 폭 {P.roadbed_min_width_m:g} m 이상 포장도로는 표고 자료에서 중심선을 따라 읽은 노면 높이로 펴서 지형에"
            " 끼워 넣음 — 가로 기울기는 4차로쯤 이상만 표고 자료에서 읽고 좁은 길은 0으로 둠. 도로폭 안에 높이가 다른 면이 있는 자리는"
            " 펴지 않고 지형 그대로 둠. 다리 밑 땅 높이라 짧게 꺼진"
            f" {bc['bridgedDips']:g}곳 {bc['bridgedM']:g} m는 양 끝 높이로 이은 추정이고, 그 밑을 지나는 길은 다리(ADR-0019 보류)를"
            " 그리기 전까지 막혀 보임 (ADR-0033)")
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
            "facade": {"algorithm": FACADE_ALGORITHM, "styles": facade_kinds},
            "roofForms": forms_report,
            **({"drawings": drawings_report} if drawings_report["available"] else {}),
            "entrances": entrances_report,
            "wallSigns": signs_report,
            "register": register.report() if register else {"available": False,
                                                              "note": "건축물대장 표제부 없음 (tools/fetch-building-register.mjs)"},
            "withoutIdInSource": reader.counts["no_id"],
            "skippedUnderground": {
                "count": reader.counts["skipped_underground"],
                "note": "밖에서 보이지 않아 그리지 않은 지하 시설 — 지상층수 0이고 이름이 …역·지하주차장·지하상가·지하철인"
                        " 도형, 확실히 이어진 건축물대장이 지상 0층·지하만 있는 주차장인 도형",
                "items": sorted(reader.underground, key=lambda x: x["id"]),
            },
        },
        "siteFeatures": {"available": True, **sites.report()} if sites is not None else {"available": False},
        "roads": {**roads_b.report(), "centerlineLayer": vw.layer_ids.get(centerline_role),
                  "carriagewayPolygons": len(vw.layers.get("carriageway", [])),
                  "sidewalkPolygons": len(vw.layers.get("sidewalk", [])),
                  "markings": {**road_model.report(), "quadsInRegion": marking_quads},
                  "surfaceSource": {**surf.report(surface_layers),
                                    "quadsInRegion": {k: v for k, v in decal_quads.items() if k != "road-markings"}},
                  **({"roadbed": {**bed.report(), "cells": {f"{s:g}": int(len(m.keys)) for s, m in sorted(bed_meshes.items())}}}
                     if bed is not None else {}),
                  "underground": under.report()},
        "facilities": {"trafficLights": {**signals.report({role: vw.layer_ids[role] for role in (
            "trafficLights", "posts", "laneLinks") if vw.layer_ids.get(role)}), "inRegion": dict(sorted(fac_in_region.items())),
            "postZMinusTerrainM": {"count": len(post_dz), **({
                "p10": post_dz[len(post_dz) // 10], "median": post_dz[len(post_dz) // 2],
                "p90": post_dz[len(post_dz) * 9 // 10]} if post_dz else {})}},
            "streetLights": {**street.report(), "inRegion": dict(sorted(lamp_in_region.items())),
                             "data": lights_report or {"status": "없음 (tools/fetch-safetydata.mjs)"}},
            "busStops": {**stops.report(), "inRegion": stops_in_region,
                         "data": (BusStopSource.report(stop_data) if bus_stops is not None
                                  else {"status": "없음 (tools/fetch-gbis.mjs)"})}},
        "water": water_b.report(),
        "landcover": lc_report,
        "tiles": {"detail": tile_count, "mid": mid_tiles, "tileSizeM": T, "terrainCells": cells_total},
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


def _box_z(box) -> tuple[float, float]:
    return box[2] - box[11], box[2] + box[11]


def _solid_extent(ext, buildings):
    """도면 기반 건물(ADR-0031)은 타일보다 클 수 있어 경계 상자를 그 범위까지 넓힌다. 없으면 그대로."""
    solids = [mesh[0] for b in buildings for mesh, _ in b.solid or ()]
    if not solids:
        return ext
    lo = np.min([v.min(axis=0) for v in solids], axis=0)
    hi = np.max([v.max(axis=0) for v in solids], axis=0)
    return (min(ext[0], float(lo[0])), min(ext[1], float(lo[1])), max(ext[2], float(hi[0])), max(ext[3], float(hi[1])))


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
        *([f"- 등고선 잠금 (ADR-0018): 잠근 블록 {lk['lockedBlocks']}개 그대로 사용"
           f" · 입력이 바뀐 잠근 블록 {len(lk['inputsChanged'])}개 · 잠금에 없는 블록 {len(lk['unlockedBlocks'])}개"]
          if (lk := dem.get("contourLock")) else []),
        "",
        "## 산출 요약",
        "",
        f"- 건물 {b['inRegion']}동 (원자료에서 읽은 수 {b['read']}, 식별자 없음 {b['withoutIdInSource']})",
        f"- 높이 근거: 건축물대장 {b.get('heightRegister', 0)} · 대장 면적 대조 {b.get('heightRegisterAreaMatched', 0)}"
        f" · 브이월드 높이 {b['heightSource']} · 층수 기반 추정 {b['heightEstimatedFromFloors']} · 1층 가정 {b['heightAssumedOneFloor']}",
        *([f"- 창 배열 (추정, ADR-0019): {json.dumps(b['facade']['styles'], ensure_ascii=False)}"] if b.get("facade") else []),
        f"- 사용 필드: {json.dumps(b['fieldsUsed'], ensure_ascii=False)}",
        f"- 도로: {json.dumps(r['roads'], ensure_ascii=False)}",
        f"- 하천: {json.dumps(r['water'], ensure_ascii=False)}",
        f"- 지표 피복: {json.dumps(r.get('landcover', {}), ensure_ascii=False)}",
        f"- 가로등·보안등: {json.dumps(r.get('facilities', {}).get('streetLights', {}).get('inRegion', {}), ensure_ascii=False)}"
        f" · 좌표 검사 {json.dumps(r.get('facilities', {}).get('streetLights', {}).get('checks', {}), ensure_ascii=False)}",
        *([f"- 버스 정류소: {bs.get('inRegion', 0)}곳 · 자료 {bs.get('data', {}).get('status')}"
           f" · 좌표 검사 {json.dumps(bs.get('check', {}), ensure_ascii=False)}"]
          if (bs := r.get('facilities', {}).get('busStops')) else []),
        f"- 근경 타일 {r['tiles']['detail']}개 ({r['tiles']['tileSizeM']:g} m), 중간 단계 {r['tiles'].get('mid', 0)}개, "
        f"지형 칸 {r['tiles']['terrainCells']}개",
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
