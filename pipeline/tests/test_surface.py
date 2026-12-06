"""정밀도로지도 노면 (ADR-0013): 출처 차선·정지선·횡단보도 줄무늬·과속방지턱, 추정 차선과 겹치지 않게."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import shapely

from mytown_pipeline.build import build_region
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.roads import MarkingMesh, RoadModel
from mytown_pipeline.sources import Feature
from mytown_pipeline.surface import RoadDirections, SurfaceMarks

from .conftest import X0, Y0, fc, line_feature, poly_feature, square
from .test_build import _tiles
from .test_roads import _add_centerlines, _f

P = BuildParams()
ident = lambda g: g  # noqa: E731
EAST = RoadDirections([np.array([[-100.0, 0.0], [100.0, 0.0]])], 30.0)  # 동서로 난 도로 하나


def _line(coords, type_, kind):
    return Feature(shapely.LineString(coords), {"type": type_, "kind": kind})


def test_line_codes_choose_colour_width_and_dashes():
    s = SurfaceMarks(P)
    pieces = s.lines([
        _line([[0, 0], [40, 0]], "212", "503"),  # 백색 단선 점선 (차선)
        _line([[0, 10], [40, 10]], "121", "501"),  # 황색 복선 실선 (중앙선)
        _line([[0, 20], [0, 32]], "211", "530"),  # 정지선
        _line([[0, 40], [40, 40]], "312", "504"),  # 청색 점선 (버스전용차로)
        _line([[0, 50], [40, 50]], "9", "501"),  # 알 수 없는 type → 긋지 않음
    ], ident)
    by = lambda y: [p for p in pieces if abs(p[0][:, 1].mean() - y) < 1]  # noqa: E731
    dash = by(0)
    assert len(dash) == 5 and all(p[1] == "white" for p in dash)  # 3 m 칠·5 m 빈칸 → 0,8,16,24,32
    assert sum(np.hypot(*np.diff(p[0], axis=0).T).sum() for p in dash) == pytest.approx(15.0)
    yellow = by(10)
    assert len(yellow) == 2 and {p[1] for p in yellow} == {"yellow"}
    gap = abs(yellow[0][0][0, 1] - yellow[1][0][0, 1])
    assert gap == pytest.approx(P.double_line_gap_m + P.marking_line_width_m)
    stop = [p for p in pieces if p[0][:, 0].max() < 1]
    assert len(stop) == 1 and stop[0][2] == P.stop_line_width_m
    assert {p[1] for p in by(40)} == {"blue"}
    assert not by(50) and s.counts["lines:skipped-type:9"] == 1


def test_mixed_double_line_dashes_one_side():
    s = SurfaceMarks(P)
    left = s.lines([_line([[0, 0], [40, 0]], "223", "505")], ident)  # 백색 복선, 왼쪽 점선
    upper = [p for p in left if p[0][0, 1] > 0]  # 선 방향(동쪽) 기준 왼쪽 = 북쪽
    lower = [p for p in left if p[0][0, 1] < 0]
    assert len(upper) > 1 and len(lower) == 1


def test_crosswalk_stripes_run_with_traffic_inside_the_area():
    s = SurfaceMarks(P)
    area = Feature(shapely.box(-2, -8, 2, 8), {"type": "5", "kind": "5321"})  # 도로를 가로지르는 4 m × 16 m
    arrow = Feature(shapely.box(10, 0, 11, 5), {"type": "1", "kind": "5371"})
    pieces = s.crosswalks([area, arrow], ident, EAST)
    assert len(pieces) == 15  # 줄 가운데가 원점 기준 1 m 간격 자리(-7 … 7)이고 줄 전체가 면 안에 드는 것
    for coords, style, width in pieces:
        assert style == "white" and width == P.crosswalk_stripe_m
        assert np.allclose(coords[:, 1], coords[0, 1])  # 차가 다니는 방향(동서)으로 그은 줄
        assert coords[:, 0].min() == pytest.approx(-2) and coords[:, 0].max() == pytest.approx(2)
    ys = sorted(p[0][0, 1] for p in pieces)
    assert np.allclose(np.diff(ys), 1.0) and ys[0] == pytest.approx(-7.0)
    # 나뉜 면 두 개의 줄무늬가 같은 자리에서 이어진다
    halves = [Feature(shapely.box(-2, -8.2, 0, 7.9), {"kind": "5321"}), Feature(shapely.box(0, -8.2, 2, 7.9), {"kind": "5321"})]
    a, b = (sorted(p[0][0, 1] for p in SurfaceMarks(P).crosswalks([h], ident, EAST)) for h in halves)
    assert a == pytest.approx(b)
    assert s.counts["marks:notDrawn:5371"] == 1  # 화살표는 모양 근거가 없어 그리지 않는다
    assert s.counts["crosswalks:direction:shape"] == 1  # 길쭉한 면은 짧은 변이 진행 방향
    # 교차로에서 가장 가까운 중심선이 가로지르는 도로여도 면 모양을 따른다
    north = RoadDirections([np.array([[0.0, -100.0], [0.0, 100.0]])], 30.0)
    same = SurfaceMarks(P).crosswalks([area], ident, north)
    assert [p[0].tolist() for p in same] == [p[0].tolist() for p in pieces]
    # 정사각형에 가까우면 도로 방향
    s2 = SurfaceMarks(P)
    sq = s2.crosswalks([Feature(shapely.box(-4, -4, 4, 4), {"kind": "5321"})], ident, north)
    assert sq and all(np.allclose(p[0][:, 0], p[0][0, 0]) for p in sq) and s2.counts["crosswalks:direction:road"] == 1


def test_speed_bump_rises_along_traffic():
    s = SurfaceMarks(P)
    bump = Feature(shapely.box(-1.8, -3, 1.8, 3), {"type": "2"})  # 진행 방향(동서) 3.6 m, 도로 너비 6 m
    pieces = s.bumps([bump], ident, EAST)
    assert pieces and {p[1] for p in pieces} == {"yellow", "white"}
    flat = lambda x, y: np.zeros_like(x)  # noqa: E731
    mesh = MarkingMesh(pieces, P, flat)
    z = mesh.positions[:, 2] - P.marking_lift_m
    x = mesh.positions[:, 0]
    assert z.max() == pytest.approx(P.speed_bump_height_m, abs=0.005)
    assert np.all(z[np.abs(x) > 1.75] < 0.01)  # 가장자리는 지면 높이
    assert np.all(z[np.abs(x) < 0.1] > 0.095)  # 가운데가 가장 높다
    # 띠는 방지턱 외곽으로 잘린 면 — 정점이 외곽 밖으로 나가지 않는다 (톱니 없음)
    xy = mesh.positions[:, :2]
    assert np.all((np.abs(xy[:, 0]) <= 1.8 + 1e-6) & (np.abs(xy[:, 1]) <= 3 + 1e-6))
    area = sum(shapely.Polygon(mesh.positions[q[:3], :2]).area for q in mesh.quads)
    assert area == pytest.approx(3.6 * 6, rel=1e-6)  # 빈틈·겹침 없이 채운다


def test_source_lines_replace_estimated_markings_nearby():
    feats = [_f([[0, 0], [200, 0]], 4, 20)]
    s = SurfaceMarks(P)
    # 정밀도로지도가 있는 도로는 차로마다 선이 있어 범위가 도로 전체를 덮는다
    covered = s.coverage([_line([[0, 3], [100, 3]], "212", "503"), _line([[0, -3], [100, -3]], "212", "503")], ident)
    model = RoadModel(P).read(feats, ident)
    pieces = model.markings(covered=covered)
    assert pieces and all(p[0][:, 0].min() > 100 for p in pieces)  # 출처 선 끝(x=100)을 지나서부터
    assert model.counts["coveredBySourceM"] > 0


def _add_surface(raw: Path):
    vdir = raw / "vworld"
    y = Y0 + 100
    files = {
        "LT_L_B2SURFACELINEMARK.geojson": ("surfaceLines", fc([
            line_feature([[X0 + 160, y + 3], [X0 + 390, y + 3]], {"TYPE": "212", "KIND": "503"}),
            line_feature([[X0 + 160, y], [X0 + 390, y]], {"TYPE": "121", "KIND": "501"}),
            line_feature([[X0 + 200, y - 6], [X0 + 200, y]], {"TYPE": "211", "KIND": "530"}),
        ])),
        "LT_C_B3SURFACEMARK.geojson": ("surfaceMarks", fc([
            poly_feature(square(X0 + 203, y - 8, 4, 16), {"TYPE": "5", "KIND": "5321"}),
        ])),
        "LT_C_C4SPEEDBUMP.geojson": ("speedBumps", fc([
            poly_feature(square(X0 + 250, y - 6, 3.6, 6), {"TYPE": "2"}),
        ])),
    }
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    for name, (role, data) in files.items():
        (vdir / name).write_text(json.dumps(data), encoding="utf-8")
        manifest["files"].append({"name": name, "role": role, "layer": name.removesuffix(".geojson")})
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def _nodes(result):
    out = {}
    for path in _tiles(result):
        for node in read_glb_json(path.read_bytes())["nodes"]:
            out.setdefault(node["name"], []).append(node.get("extras"))
    return out


def test_build_draws_source_markings_and_bumps(repo: Path):
    raw = repo / "data" / "raw" / "test-dong"
    _add_centerlines(raw)
    _add_surface(raw)
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw")
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.files == b.files  # AG-05
    nodes = _nodes(a)
    src = nodes["road-markings-source"]
    assert all(e["kind"] == "roadMarkings" and e["basis"] == "source"
               and e["source"] == "vworld-2d:LT_L_B2SURFACELINEMARK,LT_C_B3SURFACEMARK" for e in src)
    assert all(e["basis"] == "estimated" and e["source"] == "vworld-2d:LT_C_C4SPEEDBUMP" for e in nodes["speed-bumps"])
    r = a.report["roads"]["surfaceSource"]
    assert r["counts"]["crosswalks"] == 1 and r["counts"]["bumps"] == 1
    assert r["counts"]["crosswalks:direction:shape"] == 1
    assert r["quadsInRegion"]["road-markings-source"] > 0 and r["quadsInRegion"]["speed-bumps"] > 0
    assert a.report["roads"]["markings"]["counts"]["coveredBySourceM"] > 0
    assert any(e.startswith("과속방지턱:") for e in a.report["estimates"])
