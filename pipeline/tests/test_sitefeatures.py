"""단지 바닥 보정 (ADR-0023)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from PIL import Image

from mytown_pipeline.groundtex import COLORS, SITE_COLORS, SITE_LINES, render_ground
from mytown_pipeline.sitefeatures import SITE_FILE, load_site_features, stripe_lines, zebra_lines

from .conftest import X0, Y0


def _doc(features, **kw):
    return {"kind": "site-features", "source": "test-viewer", "observedAt": "2026-12-09", "basis": "estimated",
            "crs": "EPSG:5179", "sites": [{"id": "s1", "name": "시험 단지", "features": features}], **kw}


def _sq(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def test_load_site_features(tmp_path: Path):
    assert load_site_features(tmp_path) is None
    path = tmp_path / SITE_FILE
    path.parent.mkdir()
    feats = [{"id": "p", "class": "parking", "polygon": _sq(0, 0, 10, 5)},
             {"id": "g", "class": "planting", "polygon": _sq(20, 0, 5, 5)},
             {"id": "d", "class": "driveway", "polygon": _sq(0, 10, 30, 6), "note": "차로"},
             {"id": "i", "class": "planting", "island": True, "polygon": _sq(5, 11, 3, 3)},
             {"id": "v", "class": "paved", "polygon": _sq(20, 10, 4, 6)}]
    path.write_text(json.dumps(_doc(feats), ensure_ascii=False), encoding="utf-8")
    s = load_site_features(tmp_path)
    assert [(f.fid, f.cls, f.stall, f.island) for f in s.features] == [
        ("p", "parking", 2.5, False), ("g", "planting", None, False), ("d", "driveway", None, False),
        ("i", "planting", None, True), ("v", "paved", None, False)]
    rep = s.report()
    assert rep["features"] == 5 and rep["islands"] == 1
    assert rep["byClass"] == {"planting": 2, "paved": 1, "driveway": 1, "parking": 1}
    assert rep["areaM2"]["driveway"] == 180.0 and rep["sites"] == [{"id": "s1", "name": "시험 단지"}]
    # 칠하는 순서: 화단 → 차로 → 포장 → 섬 화단 → 주차 → 퍼걸러, 지역 좌표로 옮김
    layer = s.local((10.0, 0.0))
    assert [c for c, *_ in layer] == ["planting", "driveway", "paved", "island", "parking"]
    assert layer[0][1].bounds == (10.0, 0.0, 15.0, 5.0)
    h = s.file_hash
    path.write_bytes(json.dumps(_doc(feats), ensure_ascii=False).replace("\n", "\r\n").encode())
    assert load_site_features(tmp_path).file_hash == h
    bad_cases = [
        ({"id": "x", "class": "lawn", "polygon": _sq(0, 0, 1, 1)}, "종류"),
        ({"id": "x", "class": "paved", "polygon": [[0, 0], [2, 2], [2, 0], [0, 2]]}, "올바른 다각형"),
        ({"id": "x", "class": "paved", "polygon": [[0, 0], [1, 1]]}, "3개"),
        ({"id": "x", "class": "paved", "polygon": _sq(0, 0, 1, 1), "stallM": 2.5}, "parking 에만"),
        ({"id": "x", "class": "parking", "polygon": _sq(0, 0, 1, 1), "stallM": 0}, "stallM"),
        ({"id": "x", "class": "paved", "polygon": _sq(0, 0, 1, 1), "island": True}, "planting 에만"),
        ({"id": "x", "class": "planting", "polygon": _sq(0, 0, 1, 1), "island": "yes"}, "true/false"),
    ]
    for bad, msg in bad_cases:
        path.write_text(json.dumps(_doc([bad]), ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError, match=msg):
            load_site_features(tmp_path)
    for kw, msg in (({"basis": "source"}, "estimated"), ({"crs": "EPSG:4326"}, "crs"), ({"kind": "x"}, "kind")):
        path.write_text(json.dumps({**_doc(feats), **kw}, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError, match=msg):
            load_site_features(tmp_path)
    path.write_text(json.dumps(_doc(feats[:1] * 2), ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="두 번"):
        load_site_features(tmp_path)


def test_repo_site_features_are_valid():
    """저장소의 단지 바닥 보정 자료는 모두 형식에 맞는다."""
    root = Path(__file__).resolve().parents[2] / "regions"
    found = 0
    for region in sorted(p for p in root.iterdir() if (p / SITE_FILE).exists()):
        s = load_site_features(region)
        assert s.features and s.observed_at and s.sites
        found += 1
    assert found >= 1


def test_stripe_lines_split_long_axis():
    lines = stripe_lines(shapely.Polygon(_sq(0, 0, 10, 5)), 2.5)
    assert len(lines) == 3, "양 끝 변에는 선을 두지 않음"
    assert sorted(round(line.coords[0][0], 6) for line in lines) == [2.5, 5.0, 7.5]
    assert all(abs(line.length - 5.0) < 1e-9 for line in lines)
    # 기울어진 열도 긴 축을 따라 나눈다
    tilted = shapely.affinity.rotate(shapely.Polygon(_sq(0, 0, 12, 5)), 37, origin=(0, 0))
    assert len(stripe_lines(tilted, 2.5)) == 4


def _png(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)


def test_render_ground_paints_site_layer():
    ext = (0.0, 0.0, 40.0, 40.0)
    site = [("planting", shapely.box(0, 0, 40, 12), None),
            ("driveway", shapely.box(0, 20, 40, 26), None),
            ("paved", shapely.box(30, 20, 34, 26), None),
            ("island", shapely.box(10, 21, 14, 25), None),
            ("parking", shapely.box(5, 26, 25, 31), 2.5),
            ("pergola", shapely.box(28, 30, 36, 38), None)]
    layers = {"site": site, "roads": shapely.box(0, 0, 4, 40), "footprints": shapely.box(30, 2, 38, 8)}
    img = _png(render_ground(ext, 80, layers))  # 0.5 m/px

    def at(x, y):  # 지역 좌표 → 화소 (북쪽이 위)
        return img[int((40 - y) * 2), int(x * 2)]

    assert np.abs(at(20, 23) - COLORS["road"]).max() <= 2, "단지 차로 = 아스팔트"
    assert np.abs(at(32, 23) - SITE_COLORS["paved"]).max() <= 2, "포장은 차로 위에"
    i = at(12, 23)
    assert i[1] > i[0] and i[1] > i[2], "섬 화단은 차로 위에 다시 녹색"
    g = at(20, 6)
    assert g[1] > g[0] and g[1] > g[2], "화단은 녹색 (질감 있음)"
    assert np.abs(at(2, 6) - COLORS["road"]).max() <= 2, "공공 도로(차도 자료 없으면 전체가 차도)가 화단 위에 칠해짐"
    assert np.abs(at(34, 5) - COLORS["footprint"]).max() <= 2, "건물 바닥이 맨 위"
    stalls = img[int((40 - 29) * 2), 10:50]  # 주차 열 가운데 줄
    light = stalls.mean(axis=1) > np.mean(COLORS["road"]) + 30  # 15 cm 선은 0.5 m/px 에서 아스팔트와 섞여 옅게 보인다
    assert 4 <= light.sum() <= 10, "주차 칸 선 (2.5 m 간격, 20 m 열)"
    assert np.abs(at(32, 34) - SITE_COLORS["pergola"]).max() <= 50
    # 같은 입력이면 같은 바이트, 단지 층이 없으면 그 전과 같은 그림 (다른 동 산출물이 바뀌지 않음)
    assert render_ground(ext, 80, layers) == render_ground(ext, 80, layers)
    plain = {k: v for k, v in layers.items() if k != "site"}
    assert render_ground(ext, 80, plain) == render_ground(ext, 80, {**plain, "site": []})
    # 성긴 단계(4 m/px)에서는 칸 선을 그리지 않는다
    coarse = _png(render_ground(ext, 10, layers))
    assert coarse[int((40 - 29) / 4), 2:6].mean(axis=1).max() < np.mean(COLORS["road"]) + 10


def test_entrance_opens_roadside_and_crosswalk_stripes():
    """차량 출입구: 길가·보도는 단지 바닥보다 나중에 칠해 출입구를 막는다. entrance 면은 길가·보도 위, 차도 아래에 다시
    차로 색으로 칠한다. 횡단보도 줄무늬는 면의 짧은 축(차가 드나드는 방향)과 나란하고 긴 축을 따라 가운데 맞춤."""
    ext = (0.0, 0.0, 40.0, 40.0)
    roads = shapely.box(0, 0, 40, 15)  # 도로폭 전체 (y 0~15), 차도 y 0~7, 그 위 길가·보도
    layers = {"site": [("driveway", shapely.box(16, 15, 24, 40), None)], "roads": roads,
              "carriageway": shapely.box(0, 0, 40, 7), "sidewalks": shapely.box(0, 10, 40, 15)}
    img = _png(render_ground(ext, 80, layers))

    def at(x, y):
        return img[int((40 - y) * 2), int(x * 2)]

    assert np.abs(at(20, 12) - COLORS["sidewalk"]).max() <= 2, "보정 전: 출입구가 보도로 막힘"
    opened = _png(render_ground(ext, 80, {**layers, "siteOverRoad": [shapely.box(16, 5, 24, 15)]}))
    at2 = lambda x, y: opened[int((40 - y) * 2), int(x * 2)]  # noqa: E731
    assert np.abs(at2(20, 12) - SITE_COLORS["driveway"]).max() <= 2 and np.abs(at2(20, 9) - COLORS["road"]).max() <= 2
    assert np.abs(at2(10, 12) - COLORS["sidewalk"]).max() <= 2, "출입구 밖 보도는 그대로"
    assert np.abs(at2(20, 3) - COLORS["road"]).max() <= 2, "차도가 그 위를 덮음"
    # 6.5 m × 2.1 m 횡단보도: 0.5 m 줄 + 0.5 m 사이 → 7줄(양 끝 줄이 면 끝에 닿음), 각 줄은 짧은 축(2.1 m) 방향
    cw = shapely.box(16.75, 10, 23.25, 12.1)
    ls = zebra_lines(cw, 0.5, 0.5)
    assert len(ls) == 7 and all(abs(l.length - 2.1) < 1e-9 for l in ls)
    xs = sorted(l.coords[0][0] for l in ls)
    assert xs[0] - cw.bounds[0] == pytest.approx(cw.bounds[2] - xs[-1]) and xs[1] - xs[0] == pytest.approx(1.0)
    assert zebra_lines(shapely.box(0, 0, 0.3, 0.4), 0.5, 0.5) == [], "줄무늬 하나보다 짧은 면"


def test_build_paints_site_features_only_on_ground(repo: Path):
    """단지 바닥 보정: 입력 해시·보고서에 남고 지면 그림만 바뀐다 — 지형·건물 메시는 그대로 (ADR-0018, AG-05)."""
    from .test_build import _build, _glb_arrays, _tiles

    plain = _build(repo, out="plain")
    assert plain.report["siteFeatures"] == {"available": False}
    path = repo / "regions" / "test-dong" / SITE_FILE
    path.parent.mkdir()
    path.write_text(json.dumps(_doc([
        {"id": "d", "class": "driveway", "polygon": _sq(X0 + 90, Y0 + 40, 60, 8)},
        {"id": "g", "class": "planting", "polygon": _sq(X0 + 90, Y0 + 100, 40, 40)},
    ])), encoding="utf-8")
    a = _build(repo, out="a")
    b = _build(repo, out="b")
    assert a.build != plain.build and a.build == b.build and a.files == b.files
    rep = a.report["siteFeatures"]
    assert rep["available"] and rep["features"] == 2 and rep["byClass"] == {"planting": 1, "driveway": 1}
    assert a.report["rawFiles"][SITE_FILE] == load_site_features(repo / "regions" / "test-dong").file_hash
    assert any(e.startswith("대지 바닥") for e in a.report["estimates"])
    changed = 0
    for pa, pp in zip(sorted(_tiles(a)), sorted(_tiles(plain))):
        _, arr_a = _glb_arrays(pa.read_bytes())
        _, arr_p = _glb_arrays(pp.read_bytes())
        assert arr_a.keys() == arr_p.keys()
        for k in arr_a:
            assert arr_a[k][0].tobytes() == arr_p[k][0].tobytes(), f"{pa.name} {k} 메시가 바뀜"
        changed += pa.read_bytes() != pp.read_bytes()
    assert changed, "지면 그림이 바뀐 타일이 있어야 함"


def test_playground_field_track_court_and_colors(tmp_path):
    """놀이터·운동장·트랙·체육 코트 (ADR-0023 7장): 포장 위에 트랙 → 운동장 → 코트 → 놀이터 순서, 관찰한 대표색."""
    feats = [{"id": "pg", "class": "playground", "polygon": _sq(30, 0, 6, 6), "color": "#b9a27e"},
             {"id": "fd", "class": "field", "polygon": _sq(2, 2, 16, 8), "color": "#4f8a3c"},
             {"id": "tr", "class": "track", "polygon": _sq(0, 0, 20, 12)},
             {"id": "ct", "class": "court", "polygon": _sq(22, 0, 6, 6)},
             {"id": "yd", "class": "paved", "polygon": _sq(-2, -2, 42, 16), "color": "#cfc9bd"}]
    path = tmp_path / SITE_FILE
    path.parent.mkdir()
    path.write_text(json.dumps(_doc(feats), ensure_ascii=False), encoding="utf-8")
    s = load_site_features(tmp_path)
    layer = s.local((0.0, 0.0))
    assert [(c, col) for c, _, _, col in layer] == [
        ("paved", (207, 201, 189)), ("track", None), ("field", (79, 138, 60)), ("court", None),
        ("playground", (185, 162, 126))]
    ext = (-4.0, -4.0, 44.0, 44.0)
    img = _png(render_ground(ext, 96, {"site": layer}))  # 0.5 m/px

    def at(x, y):
        return img[int((ext[3] - y) / 0.5), int((x - ext[0]) / 0.5)].astype(int)

    assert np.abs(at(10, 6) - (79, 138, 60)).max() <= 2, "운동장은 트랙 위에"
    assert np.abs(at(1, 1) - SITE_COLORS["track"]).max() <= 2
    assert np.abs(at(25, 3) - SITE_COLORS["court"]).max() <= 2
    assert np.abs(at(33, 3) - (185, 162, 126)).max() <= 2
    assert np.abs(at(38, 12) - (207, 201, 189)).max() <= 2
    for bad, msg in (({"id": "x", "class": "parking", "polygon": _sq(0, 0, 5, 5), "color": "#ffffff"}, "color 는"),
                     ({"id": "x", "class": "field", "polygon": _sq(0, 0, 5, 5), "color": "#FFF"}, "#rrggbb")):
        path.write_text(json.dumps(_doc([bad]), ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError, match=msg):
            load_site_features(tmp_path)
