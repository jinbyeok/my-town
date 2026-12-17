"""도로면 끼워 넣기 (ADR-0033): 노면 높이, 높이가 다른 도로 나누기, 이웃 칸과의 이음, 재현성."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import shapely

from mytown_pipeline.build import build_region
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.roadbed import CONFLICT_GAP_M, Roadbed, RoadbedMesh, find_dips, smooth_profile
from mytown_pipeline.roads import MarkingMesh, Road, drape, subdivide
from mytown_pipeline.terrain import cell_centers, terrain_primitive

P = BuildParams(roadbed=True)
AREA = shapely.box(-200, -200, 200, 200)


def road(idx, coords, lanes=2, width=8.0, carriage=6.0):
    return Road(idx, np.asarray(coords, dtype=np.float64), lanes, width, True, False, False, carriage)


def cut(x, y):
    """비탈을 깎아 낸 도로: y = 3 을 중심으로 폭 9 m 는 x 방향 2 % 오르막의 평평한 노면, 그 밖은 60 % 비탈."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    d = y - 3.0
    return 50 + 0.02 * x + np.where(np.abs(d) <= 4.5, 0.0, np.sign(d) * (np.abs(d) - 4.5) * 0.6 + np.sign(d) * 2.0)


def test_find_dips_bridges_only_short_drops():
    s = np.arange(0, 201, 2.0)
    flat = 100 + 0.02 * s
    dip = np.where((s > 90) & (s < 116), flat - 6, flat)
    (a, b), = find_dips(s, dip, 80.0)
    assert s[a] <= 90 and s[b] >= 116 and s[b] - s[a] < 50
    assert find_dips(s[::-1].max() - s[::-1], dip[::-1], 80.0)  # 거꾸로 봐도 찾는다
    assert find_dips(s, np.where((s > 40) & (s < 160), flat - 6, flat), 80.0) == []  # 긴 다리는 잇지 않는다
    assert find_dips(s, flat, 80.0) == []
    assert find_dips(s, np.where(s > 90, flat - 6, flat), 80.0) == []  # 내려가기만 하는 곳


def test_smooth_profile_keeps_straight_grades():
    s = np.arange(0, 61, 2.0)
    assert np.allclose(smooth_profile(s, s, 10 + 0.07 * s, 16.0), 10 + 0.07 * s)  # 끝에서도 치우치지 않는다


def _mesh(bed, sample, step=8.0):
    return RoadbedMesh(bed, step, sample)


def test_road_in_a_cut_becomes_flat():
    line = [[-120, 3], [120, 3]]
    bed = Roadbed([road(0, line)], P, cut, AREA)
    mesh = _mesh(bed, cut)
    x = np.arange(-100, 100, 1.0)
    for off in (-3.9, 0.0, 3.9):
        y = np.full_like(x, 3 + off)
        assert np.allclose(mesh.drape(x, y, cut)[0], 50 + 0.02 * x, atol=0.02)
    before = np.array([drape(x, np.full_like(x, 3 + o), 8.0, cut)[0] for o in (-3.9, 3.9)])
    assert np.ptp(before, axis=0).max() > 2  # 지금 방식에서는 가로로 크게 기운다


def test_cells_fit_neighbours_without_gaps():
    bed = Roadbed([road(0, [[-90, -70], [20, 5], [95, 80]]), road(1, [[20, 5], [90, -60]], 1, 5.0, 3.0)], P, cut, AREA)
    mesh = _mesh(bed, cut)
    crop = (-96.0, -96.0, 96.0, 96.0)
    cx, cy = cell_centers(crop, 8.0)
    owned = np.ones(cx.shape, dtype=bool)
    terr, st = terrain_primitive(crop, 8.0, cut, 0, owned=owned & ~mesh.is_road_cell(cx, cy))
    prim, st = mesh.merge(terr, st, crop, cx, cy, owned, 0)
    assert st["cells"] == owned.size
    tri = prim.positions[prim.indices.reshape(-1, 3)]
    e1, e2 = tri[:, 1, :2] - tri[:, 0, :2], tri[:, 2, :2] - tri[:, 0, :2]
    area2 = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    assert (area2 > 0).all() and np.isclose(area2.sum() / 2, 192.0 ** 2)  # 모두 위를 보고, 빈 곳·겹침이 없다
    _, key = np.unique(np.round(tri.reshape(-1, 3), 3), axis=0, return_inverse=True)
    key = key.reshape(-1, 3)
    edges = np.sort(np.concatenate([key[:, [0, 1]], key[:, [1, 2]], key[:, [2, 0]]]), axis=1)
    u, at, n = np.unique(edges, axis=0, return_index=True, return_counts=True)
    ends = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])[at[n == 1]]
    rim = np.isclose(np.abs(ends[..., :2]), 96.0).any(axis=2).all(axis=1)
    assert n.max() == 2 and rim.all()  # 한 면만 붙은 변은 바깥 테두리뿐
    assert prim.uvs.min() >= 0 and prim.uvs.max() <= 1


def test_untouched_cells_keep_terrain_heights():
    mesh = _mesh(Roadbed([road(0, [[-120, 3], [120, 3]])], P, cut, AREA), cut)
    x, y = np.array([5.0, 33.0, -61.0]), np.array([60.0, -41.0, 90.0])
    assert not mesh.is_road_cell(x, y).any()
    assert np.array_equal(mesh.drape(x, y, cut)[0], drape(x, y, 8.0, cut)[0])


def test_parallel_roads_at_different_heights_stay_apart():
    """옹벽을 사이에 둔 두 도로: 닿을 만큼 가까워도 각자 평평하다."""
    def wall(x, y):
        return np.where(np.asarray(y, dtype=np.float64) > 5.2, 70.0, 64.0)

    roads = [road(0, [[-120, 13], [120, 13]], 4, 15.0, 13.0), road(1, [[-120, 1], [120, 1]], 1, 7.0, 3.0)]
    bed = Roadbed(roads, P, wall, AREA)
    assert bed.counts["separatedPairs"] == 1
    assert bed.polys[0].distance(bed.polys[1]) > CONFLICT_GAP_M * 0.5
    mesh = _mesh(bed, wall)
    x = np.arange(-100, 100, 1.0)
    for y, z in ((13.0, 70.0), (7.0, 70.0), (19.0, 70.0), (1.0, 64.0), (-0.4, 64.0), (2.4, 64.0)):
        assert np.allclose(mesh.drape(x, np.full_like(x, y), wall)[0], z, atol=0.01), y


def test_wide_roads_follow_the_cross_slope():
    """가로로 5 % 기운 8차로 길. 선의 방향이 뒤집힌 두 토막이어도 이음매에서 같은 높이다."""
    def tilted(x, y):
        return 50 + 0.01 * np.asarray(x, dtype=np.float64) + 0.05 * np.asarray(y, dtype=np.float64)

    bed = Roadbed([road(0, [[-120, 0], [0, 0]], 8, 30.0, 26.0), road(1, [[120, 0], [0, 0]], 8, 30.0, 26.0)], P, tilted, AREA)
    assert bed.trim == [None, None]
    x = np.arange(-100, 100, 1.0)
    for y in (-13.0, 0.0, 13.0):
        z, n = bed.height(x, np.full_like(x, y))
        assert np.allclose(z, tilted(x, y), atol=0.05)  # 이음매 앞뒤에서 두 토막을 섞는 만큼
        assert np.allclose(n[0], np.array([-0.01, -0.05, 1]) / np.linalg.norm([0.01, 0.05, 1]), atol=2e-3)


def test_other_levels_inside_the_road_width_stay_as_terrain():
    """지하차도 진입부: 가운데 16 m 만 4 m 낮고, 도로폭 안 양옆 차로는 지상이다."""
    def trough(x, y):
        return np.where(np.abs(np.asarray(y, dtype=np.float64)) < 8, 46.0, 50.0)

    bed = Roadbed([road(0, [[-120, 0], [120, 0]], 8, 40.0, 26.0)], P, trough, AREA)
    mesh = _mesh(bed, trough)
    x = np.arange(-100, 100, 1.0)
    assert np.allclose(mesh.drape(x, np.zeros_like(x), trough)[0], 46, atol=0.01)
    for y in (-16.5, 16.5):
        assert np.allclose(mesh.drape(x, np.full_like(x, y), trough)[0], 50, atol=0.01)
    assert bed.counts["otherLevelM2"] > 0 and bed.counts["unevenM"] == 0


def test_a_slope_beside_the_road_is_still_flattened():
    """도로폭 안이라도 비탈이면 다른 면이 아니다 — 도로 자리가 조금 어긋난 것이라 편다."""
    def bank(x, y):
        return 50 + np.maximum(np.asarray(y, dtype=np.float64) - 5, 0) * 0.6

    bed = Roadbed([road(0, [[-120, 0], [120, 0]], 4, 18.0, 13.0)], P, bank, AREA)
    assert bed.trim == [None]
    x = np.arange(-100, 100, 1.0)
    assert np.allclose(_mesh(bed, bank).drape(x, np.full_like(x, 8.0), bank)[0], 50, atol=0.01)


def test_unknown_road_level_falls_back_to_terrain():
    """차도의 절반 넘게 한 높이가 아닌 구간은 펴지 않고, 앞뒤 노면 높이는 그 구간에 끌려가지 않는다."""
    def messy(x, y):
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        return np.where((x > 0) & (x < 100), 50 + (y + 13) * 0.5, 50.0)

    bed = Roadbed([road(0, [[-150, 0], [150, 0]], 1, 28.0, 26.0)], P, messy, AREA)
    mesh = _mesh(bed, messy)
    assert 95 < bed.counts["unevenM"] < 115
    x = np.arange(20.0, 80.0)
    assert np.allclose(mesh.drape(x, np.full_like(x, 4.0), messy)[0], drape(x, np.full_like(x, 4.0), 8.0, messy)[0], atol=0.01)
    assert np.allclose(mesh.drape(np.array([-20.0, 120.0]), np.array([4.0, 4.0]), messy)[0], 50, atol=0.05)


def test_bridge_is_filled_but_not_over_water():
    def gap(x, y):
        x = np.asarray(x, dtype=np.float64)
        return np.where(np.abs(x) < 12, 44.0, 50.0)

    r = [road(0, [[-120, 3], [120, 3]])]
    bed = Roadbed(r, P, gap, AREA)
    assert bed.counts["bridgedDips"] == 1 and np.allclose(bed.height(np.array([0.0]), np.array([3.0]))[0], 50)
    stream = shapely.box(-6, -200, 6, 200)
    wet = Roadbed(r, P, gap, AREA, stream)
    assert wet.counts["bridgedDips"] == 0 and wet.counts["dipsOverWater"] == 1
    assert wet.corridor().intersection(stream).area < 1e-6


@pytest.mark.parametrize("half,slant,dips", [(7.0, 1.2, 0), (14.0, 1.6, 1)])
def test_skewed_underpass_is_bridged(half, slant, dips):
    """비스듬한 굴다리 위: 폭의 한쪽부터 꺼져도 앞뒤 노면으로 잇는다. 솟은 곳은 잇지 않는다."""
    def skew(depth):
        return lambda x, y: np.where(np.abs(np.asarray(x, dtype=np.float64) - slant * np.asarray(y, dtype=np.float64)) < half,
                                     50.0 - depth, 50.0)

    r = [road(0, [[-150, 0], [150, 0]], 8, 30.0, 26.0)]
    bed = Roadbed(r, P, skew(6.0), AREA)
    assert bed.counts["bridgedDips"] == dips and bed.trim == [None]
    mesh, x = _mesh(bed, skew(6.0)), np.arange(-80.0, 80.0)
    for y in (-12.0, 0.0, 12.0):
        assert np.allclose(mesh.drape(x, np.full_like(x, y), skew(6.0))[0], 50, atol=0.02)
    bump = Roadbed(r, P, skew(-6.0), AREA)
    assert bump.counts["bridgedDips"] == 0 and bump.trim[0] is not None


def test_heights_do_not_depend_on_road_order():
    roads = [road(0, [[-100, 0], [0, 3]]), road(1, [[0, 3], [100, 3]]), road(2, [[0, 3], [0, 90]], 1, 5.0, 3.0)]
    a = Roadbed(roads, P, cut, AREA)
    b = Roadbed(roads[::-1], P, cut, AREA)
    x, y = np.array([-40.0, -1.0, 0.5, 60.0, 1.0]), np.array([1.0, 3.0, 5.0, 2.0, 40.0])
    assert np.allclose(a.height(x, y)[0], b.height(x, y)[0], atol=1e-9)


def test_narrow_and_unpaved_roads_are_left_alone():
    narrow = road(0, [[-100, 0], [100, 0]], 1, 2.0, 2.0)
    dirt = replace(road(1, [[-100, 30], [100, 30]]), paved=False)
    bed = Roadbed([narrow, dirt], P, cut, AREA)
    assert bed.roads == [] and not len(_mesh(bed, cut).keys)


def test_markings_lie_on_the_roadbed():
    mesh = _mesh(Roadbed([road(0, [[-120, 3], [120, 3]])], P, cut, AREA), cut)
    m = MarkingMesh([(np.array([[-100.0, 3.0], [100.0, 3.0]]), "yellow")], P, cut, mesh)
    assert np.allclose(m.positions[:, 2], 50 + 0.02 * m.positions[:, 0] + P.marking_lift_m, atol=0.02)
    p = subdivide(np.array([[0.0, 0.0], [5.0, 0.0], [6.0, 0.0]]), 2.0)
    assert np.hypot(*np.diff(p, axis=0).T).max() <= 2.0 and np.allclose(p[[0, -1]], [[0, 0], [6, 0]])


@pytest.mark.parametrize("on", [False, True])
def test_build_is_reproducible_and_on_by_default(repo: Path, tmp_path: Path, on: bool):
    region = load_region(repo / "regions" / "test-dong")
    assert region.params.roadbed is True
    region = replace(region, params=replace(region.params, roadbed=on))
    digests = []
    for name in ("a", "b"):
        r = build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=tmp_path / name)
        assert ("roadbed" in r.report["roads"]) is on
        digests.append({p.relative_to(r.build_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(r.build_dir.rglob("*")) if p.is_file()})
    assert digests[0] == digests[1]
    if on:
        assert r.report["roads"]["roadbed"]["counts"]["roads"] == 2
        assert json.dumps(r.report, ensure_ascii=False).count("도로면:") == 1
