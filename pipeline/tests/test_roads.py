"""도로 노면 (ADR-0011): 차도 폭·차선 배치 추정, 교차로 비움, 지형에 붙이기, 동 경계에서 한 번만 그리기."""

from __future__ import annotations

import json
import math
import struct
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import shapely

from mytown_pipeline.build import build_region
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.roads import MarkingMesh, Road, RoadModel, drape, lane_layout, split_at_grid
from mytown_pipeline.sources import Feature

from .conftest import NEIGHBOR_RAW, TEST_RAW, X0, Y0, fc, line_feature
from .test_build import _tiles

P = BuildParams()


def _road(lanes, width, divided=False, oneway=False, paved=True):
    r = Road(0, np.array([[0.0, 0.0], [100.0, 0.0]]), lanes, width, paved, divided, oneway)
    lane_layout(r, P)
    return r


def test_lane_layout_rules():
    r = _road(4, 20.0)  # 양방향 4차로: 황색 복선 + 방향마다 차선 1줄
    assert r.carriage == pytest.approx(13.0) and r.skip is None
    assert r.lines == ((-3.25, "white_dash"), (-0.15, "yellow"), (0.15, "yellow"), (3.25, "white_dash"))
    r = _road(2, 10.0)  # 양방향 2차로: 황색 실선 하나, 나머지 4 m 는 길가
    assert r.carriage == pytest.approx(6.0) and r.lines == ((0.0, "yellow"),)
    r = _road(2, 5.0)  # 좁은 길: 도로폭에 맞춰 줄이고 중앙선 없음
    assert r.carriage == pytest.approx(5.0) and r.lines == () and r.skip == "narrow"
    r = _road(8, 40.0, divided=True)  # 분리대: 황색 없이 분리대 가장자리부터 차로
    assert r.carriage == pytest.approx(8 * 3.25 + 2.0) and r.median == pytest.approx(2.0)
    assert [o for o, _ in r.lines] == pytest.approx([-10.75, -7.5, -4.25, 4.25, 7.5, 10.75])
    assert {s for _, s in r.lines} == {"white_dash"}
    r = _road(2, 10.0, oneway=True)  # 일방통행 2차로: 가운데 차선 하나
    assert r.lines == ((0.0, "white_dash"),)
    assert _road(1, 3.0).skip == "one-lane" and _road(1, 3.0).lines == ()
    assert _road(3, 15.0).skip == "odd-lanes" and _road(3, 15.0).lines == ()  # 방향별 배분을 알 수 없음
    r = _road(2, 4.0, paved=False)
    assert r.skip == "unpaved" and r.carriage == 0.0
    r = _road(0, 9.0)  # 차로수 없음: 도로폭 전체가 차도, 차선 없음
    assert r.skip == "no-lanes" and r.carriage == 9.0 and r.lines == ()


def _f(coords, lanes, width, dvyn="CSU002", onsd="ITH002", pvqt="RDQ006"):
    return Feature(shapely.LineString(coords), {"rdln": f"{lanes}.000000", "rvwd": str(width), "dvyn": dvyn,
                                                "onsd": onsd, "pvqt": pvqt})


def test_markings_stop_at_crossings_but_run_past_alleys():
    feats = [
        _f([(-100, 0), (0, 0)], 4, 20), _f([(0, 0), (50, 0)], 4, 20), _f([(50, 0), (100, 0)], 4, 20),  # 큰길
        _f([(0, -100), (0, 0)], 2, 10), _f([(0, 0), (0, 100)], 2, 10),  # 2차로 교차
        _f([(50, 0), (50, 60)], 1, 4),  # 1차로 골목
        _f([(-60, 0), (-60, -50)], 2, 6, pvqt="RDQ005"),  # 비포장
    ]
    model = RoadModel(P).read(feats, lambda g: g)
    pieces = model.markings()
    assert pieces
    for coords, style in pieces:
        horizontal = np.ptp(coords[:, 0]) >= np.ptp(coords[:, 1])
        dist = np.hypot(coords[:, 0], coords[:, 1]).min()
        # 큰길 차선은 2차로 도로 가장자리(5 m) + 2 m, 2차로 도로 중앙선은 큰길 가장자리(10 m) + 2 m 앞에서 멈춘다
        inner = math.cos(math.pi / 32)  # 원을 32각형으로 근사한다
        assert dist >= (7.0 if horizontal else 12.0) * inner - 1e-6, (style, dist)
    yellow_x = [c for c, s in pieces if s == "yellow" and abs(c[0, 1]) < 1]
    assert any(c[:, 0].min() < 40 and c[:, 0].max() > 60 for c in yellow_x), "골목 입구에서는 중앙선이 이어진다"
    assert any(c[:, 0].max() < -6.9 for c in yellow_x) and any(c[:, 0].min() > 6.9 for c in yellow_x)
    dashes = [c for c, s in pieces if s == "white_dash"]
    lengths = sorted(round(shapely.LineString(c).length, 6) for c in dashes)
    assert lengths[-1] == pytest.approx(P.lane_dash_m)
    surf = model.surfaces()
    assert surf["unpaved"].area > 0 and not surf["carriageway"].contains(shapely.Point(-60, -30))
    assert surf["carriageway"].contains(shapely.Point(80, 6.4)) and not surf["carriageway"].contains(shapely.Point(80, 7))
    rep = model.report()
    assert rep["basis"] == "estimated" and rep["counts"]["skip:unpaved"] == 1 and rep["counts"]["skip:one-lane"] == 1


def test_no_markings_over_water():
    """교량 자료가 없으므로 하천 위에는 차선을 긋지 않는다."""
    feats = [_f([(-100, 0), (100, 0)], 4, 20)]
    river = shapely.box(-10, -50, 10, 50)
    model = RoadModel(P).read(feats, lambda g: g)
    pieces = model.markings(exclude=river)
    assert pieces and not any(shapely.LineString(c).intersection(river).length > 1e-6 for c, _ in pieces)
    assert model.report()["counts"]["overWaterRemovedM"] > 0


def test_markings_are_reproducible():
    feats = [_f([(-100, 0), (0, 0)], 4, 20), _f([(0, 0), (0, 100)], 2, 10), _f([(0, 0), (100, 3)], 4, 20)]
    a = RoadModel(P).read(feats, lambda g: g).markings()
    b = RoadModel(P).read(feats, lambda g: g).markings()
    assert len(a) == len(b) and all(sa == sb and np.array_equal(ca, cb) for (ca, sa), (cb, sb) in zip(a, b))


def test_split_at_grid_keeps_pieces_inside_one_triangle():
    coords = np.array([[-3.3, 1.7], [21.9, 13.1], [30.0, -9.5]])
    p = split_at_grid(coords, 8.0)
    mid = (p[:-1] + p[1:]) / 2
    for (a, b), m in zip(zip(p[:-1], p[1:]), mid):
        cell = np.floor(m / 8.0)
        for q in (a, b):  # 조각 끝점이 같은 칸·같은 삼각형 쪽(대각선 x − y)에 있다
            f = q / 8.0 - cell
            assert -1e-9 <= f[0] <= 1 + 1e-9 and -1e-9 <= f[1] <= 1 + 1e-9
            fm = m / 8.0 - cell
            assert (f[0] - f[1]) * (fm[0] - fm[1]) >= -1e-9


def test_drape_follows_terrain_triangles():
    plane = lambda x, y: 0.1 * x - 0.05 * y + 3.0  # noqa: E731
    x = np.array([0.0, 3.3, 7.9, -12.4, 100.1])
    y = np.array([0.0, 6.1, 0.2, 5.5, -33.3])
    z, n = drape(x, y, 8.0, plane)
    assert np.allclose(z, plane(x, y))  # 평면은 삼각형 보간으로 그대로
    expect = np.array([-0.1, 0.05, 1.0]) / math.sqrt(1 + 0.01 + 0.0025)
    assert np.allclose(n, expect)
    bumpy = lambda x, y: np.sin(x / 7.0) * 3 + np.cos(y / 5.0) * 2  # noqa: E731
    gx = np.array([8.0, 16.0, 24.0])
    gy = np.array([0.0, 8.0, -8.0])
    assert np.allclose(drape(gx, gy, 8.0, bumpy)[0], bumpy(gx, gy))  # 격자점에서는 지형 정점과 같다
    # 칸 안: 지형 메시의 두 삼각형 (a,b,c),(a,c,d) 보간과 같다
    za, zb, zc, zd = bumpy(np.array([0.0, 8, 8, 0]), np.array([0.0, 0, 8, 8]))
    zu = drape(np.array([6.0]), np.array([2.0]), 8.0, bumpy)[0][0]  # fx ≥ fy → (a,b,c)
    assert zu == pytest.approx(za + 0.75 * (zb - za) + 0.25 * (zc - zb))
    zl = drape(np.array([2.0]), np.array([6.0]), 8.0, bumpy)[0][0]  # (a,c,d)
    assert zl == pytest.approx(za + 0.75 * (zd - za) + 0.25 * (zc - zd))


def test_marking_mesh_drops_quads_without_elevation():
    pieces = [(np.array([[-20.0, 1.0], [20.0, 1.0]]), "yellow")]
    sample = lambda x, y: np.where(x < 0, np.nan, 10.0)  # noqa: E731
    mesh = MarkingMesh(pieces, P, sample)
    assert len(mesh.quads) and (mesh.mids[:, 0] > 0).all()
    assert np.allclose(mesh.positions[np.unique(mesh.quads), 2], 10.0 + P.marking_lift_m)


# ---- 동 제작 ------------------------------------------------------------------------------------------------

def _add_centerlines(raw: Path):
    vdir = raw / "vworld"
    feats = [
        line_feature([[X0 - 20, Y0 + 100], [X0 + 150, Y0 + 100]], {"RDLN": "4.0", "RVWD": "20", "DVYN": "CSU002",
                                                                   "ONSD": "ITH002", "PVQT": "RDQ006"}),
        line_feature([[X0 + 150, Y0 + 100], [X0 + 690, Y0 + 100]], {"RDLN": "4.0", "RVWD": "20", "DVYN": "CSU002",
                                                                    "ONSD": "ITH002", "PVQT": "RDQ006"}),
        line_feature([[X0 + 150, Y0 - 20], [X0 + 150, Y0 + 100]], {"RDLN": "2.0", "RVWD": "10", "DVYN": "CSU002",
                                                                   "ONSD": "ITH002", "PVQT": "RDQ006"}),
        line_feature([[X0 + 150, Y0 + 100], [X0 + 150, Y0 + 320]], {"RDLN": "2.0", "RVWD": "10", "DVYN": "CSU002",
                                                                    "ONSD": "ITH002", "PVQT": "RDQ006"}),
    ]
    (vdir / "LT_L_N3A0020000.geojson").write_text(json.dumps(fc(feats)), encoding="utf-8")
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"].append({"name": "LT_L_N3A0020000.geojson", "role": "roadCenterlines", "layer": "LT_L_N3A0020000"})
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def _markings_of(result):
    """동 빌드의 근경 타일에서 노면표시 사각형 중심(EPSG:5179)과 노드 extras."""
    ox, oy, _ = result.entry["origin5179"]
    centers, extras = [], []
    for path in _tiles(result):
        data = path.read_bytes()
        doc = read_glb_json(data)
        bin_off = 20 + struct.unpack_from("<I", data, 12)[0] + 8
        for node in doc["nodes"]:
            if node["name"] != "road-markings":
                continue
            extras.append(node["extras"])
            prim = doc["meshes"][node["mesh"]]["primitives"][0]
            assert "COLOR_0" in prim["attributes"]
            assert doc["materials"][prim["material"]]["name"] == "road-markings"

            def arr(i, comps, prim=prim):
                acc = doc["accessors"][i]
                bv = doc["bufferViews"][acc["bufferView"]]
                dt = {5126: "<f4", 5123: "<u2", 5125: "<u4"}[acc["componentType"]]
                a = np.frombuffer(data, dt, acc["count"] * comps, bin_off + bv["byteOffset"])
                return a.reshape(-1, comps) if comps > 1 else a

            pos = arr(prim["attributes"]["POSITION"], 3).astype(np.float64)
            enu = np.column_stack([pos[:, 0] + ox, -pos[:, 2] + oy, pos[:, 1]])
            tri = enu[arr(prim["indices"], 1).astype(np.int64)].reshape(-1, 3, 3)
            centers.append(tri.mean(axis=1))
    return (np.vstack(centers) if centers else np.zeros((0, 3))), extras


@pytest.mark.parametrize("roadbed", [True, False])
def test_build_draws_estimated_markings_on_terrain(repo: Path, roadbed: bool):
    _add_centerlines(repo / TEST_RAW)
    region = load_region(repo / "regions" / "test-dong")
    region = replace(region, params=replace(region.params, roadbed=roadbed))
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw")
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.files == b.files  # AG-05
    centers, extras = _markings_of(a)
    assert len(centers) > 0
    assert all(e["kind"] == "roadMarkings" and e["basis"] == "estimated"
               and e["source"] == "vworld-2d:LT_L_N3A0020000" for e in extras)
    # 시험 DEM 은 평면 → 노면표시는 평면 + 띄운 높이에 있다
    x, y = centers[:, 0] - X0, centers[:, 1] - Y0
    lift = 80.0 + region.params.marking_lift_m
    if roadbed:  # 교차로(x = 150, y = 100)에서 먼 곳: 4차로는 평면 그대로, 2차로는 가로로 평평하다 (ADR-0033)
        main = (np.abs(y - 100) < 10) & (np.abs(x - 150) > 40)
        cross = (np.abs(x - 150) < 5) & (np.abs(y - 100) > 40)
        assert main.any() and cross.any()
        assert np.allclose(centers[main, 2], lift + 0.05 * x[main] + 0.02 * y[main], atol=2e-2)
        assert np.allclose(centers[cross, 2], lift + 0.05 * 150 + 0.02 * y[cross], atol=2e-2)
    else:
        assert np.allclose(centers[:, 2], lift + 0.05 * x + 0.02 * y, atol=2e-3)
    # 공개 범위(동 경계) 안의 칸에만
    assert (centers[:, 0] > X0 - 16).all() and (centers[:, 0] < X0 + 416).all()
    m = a.report["roads"]["markings"]
    assert m["basis"] == "estimated" and m["quadsInRegion"] > 0 and m["counts"]["marked"] == 4
    assert any(e.startswith("차선:") for e in a.report["estimates"])


def test_neighbouring_regions_draw_each_marking_once(repo: Path, neighbor: Path):
    for raw in (TEST_RAW, NEIGHBOR_RAW):
        _add_centerlines(repo / raw)
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out")
    a = build_region(load_region(repo / "regions" / "test-dong"), **kw)
    b = build_region(load_region(repo / "regions" / "neighbor-dong"), **kw)
    ca, _ = _markings_of(a)
    cb, _ = _markings_of(b)
    assert len(ca) and len(cb)
    sa = {tuple(np.round(c[:2], 2)) for c in ca}
    sb = {tuple(np.round(c[:2], 2)) for c in cb}
    assert not (sa & sb), "경계 칸의 노면표시는 한 동만 그린다"
    # 동 경계(x = X0 + 400)를 지나는 큰길 중앙선이 양쪽에서 이어진다
    near = lambda c: c[(np.abs(c[:, 0] - (X0 + 400)) < 12) & (np.abs(c[:, 1] - (Y0 + 100)) < 1)]  # noqa: E731
    assert len(near(ca)) and len(near(cb))
