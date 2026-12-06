"""정밀도로지도 일반도로 높이로 지형 맞추기 (ADR-0017). 합성 등고선(원뿔 언덕)과 합성 주행경로링크로 확인한다."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from mytown_pipeline.contours import ContourDem, ContourSource, GridParams, with_road_pins
from mytown_pipeline.roadheights import RoadHeights

from .test_contours import CX, CY, PEAK, SLOPE, cone_contours, write_contour_shp

P = GridParams(block_m=1024, cell_m=4, margin_m=256, fine_iters=40)


def cone(x, y):
    return PEAK - SLOPE * np.hypot(np.asarray(x) - CX, np.asarray(y) - CY)


def link(fid, roadtype, coords):
    return {"type": "Feature", "properties": {"ID": fid, "RoadType": roadtype},
            "geometry": {"type": "MultiLineString", "coordinates": [[list(map(float, c)) for c in coords]]}}


def write_links(raw: Path, region: str, feats: list[dict]) -> None:
    v = raw / region / "vworld"
    v.mkdir(parents=True, exist_ok=True)
    (v / "LT_L_A2LINK.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}),
                                           encoding="utf-8")
    (v / "manifest.json").write_text(json.dumps({"files": [
        {"name": "LT_L_A2LINK.geojson", "role": "laneLinks", "crs": "EPSG:5179"}]}), encoding="utf-8")


def test_index_keeps_ground_roads_once_and_follows_source(tmp_path: Path):
    raw = tmp_path / "raw"
    write_links(raw, "a-dong", [
        link("L1", 1, [(CX, CY, 100), (CX + 100, CY, 110)]),
        link("B1", "3", [(CX, CY + 50, 130), (CX + 100, CY + 50, 130)]),  # 교량: 지면이 아니다
    ])
    write_links(raw, "b-dong", [
        link("L1", 1, [(CX, CY, 200), (CX + 100, CY, 210)]),  # 이웃 동이 겹쳐 받은 같은 링크 — 앞 동 것만
        link("L2", "1.0", [(CX, CY + 80), (CX + 100, CY + 80)]),  # 높이 없는 선
    ])
    (raw / "_shared").mkdir()  # 동 폴더가 아닌 것은 건너뛴다
    rh = RoadHeights(raw, tmp_path / "cache")
    meta = rh.ensure()
    assert meta["counts"]["links"] == 1 and meta["counts"]["duplicate"] == 1
    assert meta["counts"]["excludedRoadtype3"] == 1 and meta["counts"]["noZ"] == 1

    pts = rh.points((CX - 10, CY - 10, CX + 110, CY + 100))
    assert len(pts) == 51  # 100 m 를 2 m 간격으로
    assert np.allclose(pts[:, 2], 100 + (pts[:, 0] - CX) / 10)  # 높이도 선을 따라 보간
    assert len(rh.points((CX + 500, CY + 500, CX + 600, CY + 600))) == 0

    # 원자료가 그대로면 다시 만들지 않고, 바뀌면 다시 만든다 (내용 해시)
    index = tmp_path / "cache" / "_index.json"
    stamp = index.stat().st_mtime_ns
    rh2 = RoadHeights(raw, tmp_path / "cache")
    assert rh2.ensure() == meta and index.stat().st_mtime_ns == stamp
    assert rh2.fingerprint(rh2.points((CX - 10, CY - 10, CX + 110, CY + 100))) == rh.fingerprint(pts)
    write_links(raw, "a-dong", [link("L1", 1, [(CX, CY, 101), (CX + 100, CY, 111)])])
    rh3 = RoadHeights(raw, tmp_path / "cache")
    rh3.ensure()
    pts3 = rh3.points((CX - 10, CY - 10, CX + 110, CY + 100))
    assert np.allclose(pts3[:, 2], pts[:, 2] + 1)
    assert rh3.fingerprint(pts3) != rh.fingerprint(pts)


def test_road_pins_release_nearby_contours_and_skip_stacked_cells():
    road = np.array([[100.0, 100.0, 50.0], [102.0, 100.0, 50.1]])
    x = np.array([100.0, 100.0, 100.0])
    y = np.array([110.0, 140.0, 300.0])  # 도로에서 10 m · 40 m · 200 m
    z = np.array([55.0, 55.0, 60.0])
    x2, y2, z2, c = with_road_pins(x, y, z, road, 0.0, 0.0, 512.0, P)
    assert c == {"roadPins": 2, "roadDropped": 0, "contourReleased": 1}
    assert set(zip(y2.tolist(), z2.tolist())) == {(140.0, 55.0), (300.0, 60.0), (100.0, 50.0), (100.0, 50.1)}

    # 같은 칸에 높이가 6 m 다른 도로 (입체 교차를 잘못 분류한 경우): 그 칸은 고정하지 않는다
    stacked = np.vstack([road, [[100.5, 100.5, 56.0]]])
    _, _, _, c = with_road_pins(x, y, z, stacked, 0.0, 0.0, 512.0, P)
    assert c["roadDropped"] == 2 and c["roadPins"] == 1


def test_terrain_follows_road_heights_and_blends_back(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    write_contour_shp(src / "N3L_F0010000_001.shp", cone_contours())
    # 언덕 중턱을 깎아 낸 길: 등고선 지형보다 3 m 낮다
    xs = np.arange(CX - 300, CX + 301, 10.0)
    ry = CY + 600
    raw = tmp_path / "raw"
    write_links(raw, "a-dong", [link("R1", 1, np.column_stack([xs, xs * 0 + ry, cone(xs, ry) - 3]))])
    rh = RoadHeights(raw, tmp_path / "cache" / "roads")
    rh.ensure()
    contours = ContourSource(src, tmp_path / "cache" / "idx")
    plain = ContourDem(contours, tmp_path / "cache" / "dem0", P)
    fitted = ContourDem(contours, tmp_path / "cache" / "dem1", P, roads=rh)

    on_road = np.arange(CX - 250, CX + 251, 7.0)
    want = cone(on_road, ry) - 3
    assert np.nanmax(np.abs(plain.sample(on_road, on_road * 0 + ry) - want)) > 2.5  # 등고선만으로는 3 m 어긋남
    assert np.nanmax(np.abs(fitted.sample(on_road, on_road * 0 + ry) - want)) < 0.15
    # 도로에서 먼 곳은 등고선 지형 그대로
    ang = np.linspace(np.pi * 1.2, np.pi * 1.8, 20)
    far_x, far_y = CX + 1100 * np.cos(ang), CY + 1100 * np.sin(ang)
    assert np.nanmax(np.abs(fitted.sample(far_x, far_y) - cone(far_x, far_y))) < 1.0

    ext = (CX - 500, CY + 300, CX + 500, CY + 900)
    assert plain.prepare(ext) != fitted.prepare(ext)  # 도로 점이 블록 열쇠(입력 해시)에 들어간다
    assert fitted.describe()["roadHeights"]["blocksWithRoads"] > 0
    assert "roadHeights" not in plain.describe()

    # 같은 입력이면 같은 값 (캐시를 읽어도 같다)
    again = ContourDem(contours, tmp_path / "cache" / "dem1", P, roads=RoadHeights(raw, tmp_path / "cache" / "roads"))
    assert np.array_equal(again.sample(on_road, on_road * 0 + ry), fitted.sample(on_road, on_road * 0 + ry))
    assert again.prepare(ext) == fitted.prepare(ext)
