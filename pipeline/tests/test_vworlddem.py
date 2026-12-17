"""브이월드 DEM 타일 지형 시험 (ADR-0032)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer

from mytown_pipeline import vworlddem as vd

REPO = Path(__file__).resolve().parents[2]
I0, J0 = 279540, 115906
TO_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)


class Flat:
    """등고선 지형 대신 쓰는 평면 (50 m)."""
    lock = None
    fallback = None
    fallback_blocks: set = set()

    def reset_usage(self): ...
    def prepare(self, extent): return "base"
    def describe(self): return {"method": "평면"}
    def sample(self, x, y): return np.full(np.shape(x), 50.0)


def plane(lon, lat):
    return 60.0 + (lon - 127.1) * 1000 + (lat - 37.33) * 500


def make_tiles(d: Path, missing=((I0 + 2, J0 + 2),), size=5) -> dict:
    d.mkdir(parents=True)
    hashes = {}
    for i in range(I0, I0 + size):
        for j in range(J0, J0 + size):
            if (i, j) in missing:
                continue
            f = np.arange(vd.N) / (vd.N - 1)
            lon, lat = np.meshgrid((i + f) * vd.TILE_DEG - 180, (j + f) * vd.TILE_DEG - 90)
            raw = plane(lon, lat)[::-1].astype("<f4").tobytes()  # 파일은 북쪽 행 먼저
            (d / vd.tile_name(i, j)).write_bytes(raw)
            hashes[vd.tile_name(i, j)] = hashlib.sha256(raw).hexdigest()
    m = {"tiles": len(hashes), "digest": vd.tiles_digest(hashes), "missing": [f"{i}_{j}" for i, j in missing], "fetchedAt": "2026-12-17"}
    (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return m


def at(i, j):
    """타일 단위 좌표 → (5179 x, y, 경도, 위도)"""
    lon, lat = np.asarray(i) * vd.TILE_DEG - 180, np.asarray(j) * vd.TILE_DEG - 90
    return (*TO_5179.transform(lon, lat), lon, lat)


def extent(size=5, pad=0.2):
    x, y, *_ = at(np.array([I0 + pad, I0 + size - pad]), np.array([J0 + pad, J0 + size - pad]))
    return x[0], y[0], x[1], y[1]


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    make_tiles(tmp_path / vd.DEM_DIR)
    (tmp_path / "registers").mkdir()
    return tmp_path


def test_tiles_are_read_north_row_first(root):
    dem = vd.open_dem(root, Flat())
    x, y, lon, lat = at(I0 + np.linspace(0.1, 1.9, 40), J0 + np.linspace(1.9, 0.1, 40))
    assert np.allclose(dem.sample(x, y), plane(lon, lat), atol=0.01)
    far = dem.sample(np.array([x[0] - 2000.0]), np.array([y[0]]))  # 타일 밖은 등고선 지형
    assert far[0] == 50.0


def test_missing_tile_joins_without_step_and_fades_to_contours(root):
    big = [(i, j) for i in range(I0 + 2, I0 + 6) for j in range(J0 + 2, J0 + 6)]
    make_tiles(root / "big", missing=big, size=8)
    dem = vd.VWorldDem(root / "big", json.loads((root / "big" / "manifest.json").read_text(encoding="utf-8")), Flat())
    u = np.linspace(I0 + 1.5, I0 + 4, 400)
    x, y, *_ = at(u, np.full(400, J0 + 4.0))
    z = dem.sample(x, y)
    gap = plane(*at(I0 + 2.0, J0 + 4.0)[2:]) - 50.0  # 빈 칸 가장자리의 높이 차 (약 30 m)
    assert gap > 25 and np.abs(np.diff(z)).max() < 0.07 * gap  # 보정 격자 한 칸(8 m)의 기울기보다 큰 턱이 없다
    assert abs(z[-1] - 50.0) < 0.05  # 안쪽 깊은 곳은 등고선 지형 그대로


def test_height_does_not_depend_on_prepared_extent(root):
    """이웃한 동이 서로 다른 범위로 만들어도 같은 자리는 같은 높이다 (ADR-0006)."""
    x, y, *_ = at(I0 + np.linspace(1.6, 3.4, 60), np.full(60, J0 + 2.4))
    a, b = vd.open_dem(root, Flat()), vd.open_dem(root, Flat())
    e = extent()
    a.tiles_hash(e)
    b.tiles_hash((e[0] + 100, e[1] + 120, e[2], e[3]))
    assert np.array_equal(a.sample(x, y), b.sample(x, y))


def test_hash_follows_only_tiles_in_extent(root):
    dem, e = vd.open_dem(root, Flat()), extent(2)
    h = dem.tiles_hash(e)
    assert dem.used and h == vd.open_dem(root, Flat()).tiles_hash(e)
    p = root / vd.DEM_DIR / vd.tile_name(I0 + 4, J0 + 4)  # 범위 밖 타일
    p.write_bytes(p.read_bytes()[::-1])
    assert vd.open_dem(root, Flat()).tiles_hash(e) == h
    p = root / vd.DEM_DIR / vd.tile_name(I0, J0)
    p.write_bytes(p.read_bytes()[::-1])
    assert vd.open_dem(root, Flat()).tiles_hash(e) != h
    assert dem.tiles_hash((e[0] + 1e5, e[1], e[2] + 1e5, e[3])) is None


def test_excluded_tiles_keep_contour_terrain(root):
    """보안시설 구역은 타일이 있어도 쓰지 않고, 제외 목록도 함께 잠근다."""
    cells = [(i, j) for i in range(I0 + 1, I0 + 4) for j in range(J0 + 1, J0 + 4)]
    (root / vd.EXCLUSIONS_FILE).write_text(json.dumps({"areas": [{"tiles": [f"{i}_{j}" for i, j in cells]}]}), encoding="utf-8")
    dem = vd.open_dem(root, Flat())
    x, y, lon, lat = at(np.array([I0 + 2.5, I0 + 0.5]), np.array([J0 + 2.5, J0 + 0.5]))
    z = dem.sample(x, y)
    assert abs(z[0] - 50.0) < 0.5 and abs(z[1] - plane(lon, lat)[1]) < 0.01
    dem.tiles_hash(extent())
    assert not {vd.tile_name(*c) for c in cells} & set(dem._win.hashes)
    m = json.loads((root / vd.DEM_DIR / "manifest.json").read_text(encoding="utf-8"))
    (root / vd.LOCK_FILE).write_text(json.dumps(vd.lock_record(m)), encoding="utf-8")  # 제외 없이 잠근 기록
    with pytest.raises(vd.DemLockError, match="excluded"):
        vd.open_dem(root, Flat())


def test_lock_refuses_changed_or_missing_tiles(root):
    d = root / vd.DEM_DIR
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    (root / vd.LOCK_FILE).write_text(json.dumps(vd.lock_record(m)), encoding="utf-8")
    vd.open_dem(root, Flat(), verify=True)
    p = d / vd.tile_name(I0, J0)
    p.write_bytes(p.read_bytes()[::-1])
    with pytest.raises(vd.DemLockError, match="지문"):
        vd.open_dem(root, Flat(), verify=True)
    (d / "manifest.json").write_text(json.dumps({**m, "digest": "0" * 64}), encoding="utf-8")
    with pytest.raises(vd.DemLockError, match="digest"):
        vd.open_dem(root, Flat())
    (d / "manifest.json").unlink()
    with pytest.raises(vd.DemLockError, match="자료가 없습니다"):
        vd.open_dem(root, Flat())
    base = Flat()
    assert vd.open_dem(root, base, "none") is base


def test_repo_lock_matches_code():
    p = REPO / vd.LOCK_FILE
    if not p.exists():
        pytest.skip("DEM 잠금 없음")
    lock = json.loads(p.read_text(encoding="utf-8"))
    assert (lock["algorithm"], lock["fadeM"]) == (vd.ALGORITHM, vd.FADE_M), vd.RULE
