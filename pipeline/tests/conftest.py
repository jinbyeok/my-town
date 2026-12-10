"""시험용 합성 원자료. 실제 지물이 아니며 배포물에 들어가지 않는다."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

REPO = Path(__file__).resolve().parents[2]
# 시험동·이웃동 원자료 폴더 (저장소 기준): data/raw/<시도>/<시군구>/<구>/<동> (ADR-0024). 한글 경로도 함께 시험한다
TEST_RAW = Path("data", "raw", "경기도", "성남시", "분당구", "시험동")
NEIGHBOR_RAW = Path("data", "raw", "경기도", "성남시", "분당구", "이웃동")
TO_LL = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)
X0, Y0 = 965000.0, 1932000.0  # 성남 분당 부근 EPSG:5179


def ll_ring(coords):
    xs, ys = TO_LL.transform([c[0] for c in coords], [c[1] for c in coords])
    return [[round(x, 9), round(y, 9)] for x, y in zip(xs, ys)]


def square(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]


def fc(features):
    return {"type": "FeatureCollection", "features": features}


def poly_feature(coords, props):
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ll_ring(coords)]}, "properties": props}


def line_feature(coords, props):
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": ll_ring(coords)}, "properties": props}


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "registers").mkdir(parents=True)
    shutil.copy(REPO / "registers" / "data-sources.yaml", root / "registers" / "data-sources.yaml")
    region_dir = root / "regions" / "test-dong"
    region_dir.mkdir(parents=True)
    (region_dir / "region.json").write_text(json.dumps({
        "id": "test-dong", "name": "시험동", "parents": ["경기도", "성남시", "분당구"], "parentMatch": "분당구",
        "searchBox4326": [127.0, 37.2, 127.3, 37.5], "bufferMeters": 50,
        "vworldLayers": [
            {"id": "LT_C_SPBD", "name": "건물", "role": "buildings"},
            {"id": "LT_L_SPRD", "name": "도로", "role": "roads"},
            {"id": "LT_C_WKMSTRM", "name": "하천", "role": "water"},
            {"id": "LT_C_ADEMD_INFO", "name": "주변 동", "role": "neighbors"},
        ],
        "buildParams": {"tile_size_m": 256, "terrain_step_m": 16, "root_terrain_step_m": 64,
                        "texture_m_per_px": 2.0, "root_texture_px": 256, "root_texture_m_per_px": 12.0, "far_texture_m_per_px": 24.0,
                        "mid_terrain_steps_m": [32, 64], "mid_texture_m_per_px": [4.0, 8.0]},
    }, ensure_ascii=False), encoding="utf-8")

    raw = root / TEST_RAW
    vdir = raw / "vworld"
    vdir.mkdir(parents=True)
    boundary = poly_feature(square(X0, Y0, 400, 300), {"full_nm": "경기도 성남시 분당구 시험동", "emd_cd": "41135999",
                                                        "emd_kor_nm": "시험동"})
    files = {
        "boundary.geojson": ("boundary", None, fc([boundary])),
        "LT_C_SPBD.geojson": ("buildings", "LT_C_SPBD", fc([
            poly_feature(square(X0 + 50, Y0 + 50, 30, 20), {"BD_MGT_SN": "B2", "BULD_NM": "가동", "GRO_FLO_CO": "15",
                                                             "BDTYP_CD": "02001"}),
            poly_feature(square(X0 + 200, Y0 + 120, 20, 20), {"BD_MGT_SN": "B1", "BULD_NM": "", "GRO_FLO_CO": None}),
            poly_feature(square(X0 + 600, Y0 + 50, 20, 20), {"BD_MGT_SN": "OUT", "GRO_FLO_CO": "3"}),
        ])),
        "LT_L_SPRD.geojson": ("roads", "LT_L_SPRD", fc([
            line_feature([[X0 - 20, Y0 + 100], [X0 + 420, Y0 + 100]], {"RN": "시험로", "ROAD_BT": "12"}),
            line_feature([[X0 + 150, Y0 - 20], [X0 + 150, Y0 + 320]], {"RN": "골목길", "ROAD_BT": None}),
        ])),
        "LT_C_WKMSTRM.geojson": ("water", "LT_C_WKMSTRM", fc([
            line_feature([[X0 + 10, Y0 - 20], [X0 + 10, Y0 + 320]], {"RVR_NM": "시험천"}),
        ])),
        "LT_C_ADEMD_INFO.geojson": ("neighbors", "LT_C_ADEMD_INFO", fc([
            boundary,
            poly_feature(square(X0 + 400, Y0, 300, 300), {"full_nm": "경기도 성남시 분당구 이웃동", "emd_cd": "41135998"}),
            poly_feature(square(X0 - 300, Y0, 300, 300), {"full_nm": "경기도 용인시 수지구 남의동", "emd_cd": "41465999"}),
        ])),
    }
    manifest = {"region": "test-dong", "fetchedAt": "2026-12-01T00:00:00.000Z", "files": [], "errors": []}
    for name, (role, layer, data) in files.items():
        (vdir / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        entry = {"name": name, "role": role, "count": len(data["features"])}
        if layer:
            entry["layer"] = layer
        manifest["files"].append(entry)
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    dem_dir = raw / "ngii-dem"
    dem_dir.mkdir()
    res = 5.0
    w, h = 240, 200
    left, top = X0 - 200, Y0 + 650
    xs = left + (np.arange(w) + 0.5) * res
    ys = top - (np.arange(h) + 0.5) * res
    gx, gy = np.meshgrid(xs, ys)
    z = (80.0 + 0.05 * (gx - X0) + 0.02 * (gy - Y0)).astype("float32")
    with rasterio.open(dem_dir / "dem.tif", "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
                       crs="EPSG:5179", transform=from_origin(left, top, res, res), nodata=-9999) as ds:
        ds.write(z, 1)
    return root


@pytest.fixture()
def neighbor(repo: Path) -> Path:
    """시험동과 경계를 맞댄 이웃동 (같은 원자료, 경계만 다름)."""
    region_dir = repo / "regions" / "neighbor-dong"
    region_dir.mkdir(parents=True)
    cfg = json.loads((repo / "regions" / "test-dong" / "region.json").read_text(encoding="utf-8"))
    cfg.update({"id": "neighbor-dong", "name": "이웃동", "code": "41135998"})
    (region_dir / "region.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    src = repo / TEST_RAW
    dst = repo / NEIGHBOR_RAW
    shutil.copytree(src, dst)
    boundary = poly_feature(square(X0 + 400, Y0, 300, 300), {"full_nm": "경기도 성남시 분당구 이웃동",
                                                              "emd_cd": "41135998", "emd_kor_nm": "이웃동"})
    (dst / "vworld" / "boundary.geojson").write_text(json.dumps(fc([boundary]), ensure_ascii=False), encoding="utf-8")
    mp = dst / "vworld" / "manifest.json"
    mp.write_text(json.dumps({**json.loads(mp.read_text(encoding="utf-8")), "region": "neighbor-dong"}, ensure_ascii=False),
                  encoding="utf-8")
    return region_dir
