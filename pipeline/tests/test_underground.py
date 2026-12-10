"""지하 도로 (ADR-0015): 터널·지하차도 안의 도로 자료는 그리지 않는다."""

import json

import numpy as np
import shapely

from mytown_pipeline.buildings import BuildingReader
from mytown_pipeline.register import Record, RegisterIndex
from mytown_pipeline.sources import Feature
from mytown_pipeline.underground import Underground, read_tunnel_heights


def _link(lid, roadtype, coords):
    return Feature(shapely.LineString(coords), {"id": lid, "roadtype": roadtype})


def _twin_tunnel():
    # 쌍굴 터널(유형 2): y=0, y=20 두 굴 x 0~200. 지하차도(유형 4) 하나, 일반 도로(유형 1) 하나
    return Underground(
        [_link("T1", "2", [(0, 0), (200, 0)]), _link("T2", 2, [(200, 20), (0, 20)]),
         _link("U1", "4", [(500, 0), (600, 0)]), _link("G1", "1", [(600, 0), (700, 0)])],
        [Feature(shapely.box(500, -4, 600, 4), {"roadtype": "4"}), Feature(shapely.box(600, -4, 700, 4), {"roadtype": "1"})])


def test_marks_and_lights_on_underground_links_are_removed():
    u = _twin_tunnel()
    lines = [Feature(shapely.LineString([(0, 1), (200, 1)]), {"id": "a", "r_linkid": "T1", "l_linkid": "None"}),
             Feature(shapely.LineString([(500, 1), (600, 1)]), {"id": "b", "r_linkid": "U1", "l_linkid": "T1"}),
             # 지하차도 입구 경계처럼 한쪽만 지하면 남긴다
             Feature(shapely.LineString([(590, 1), (610, 1)]), {"id": "c", "r_linkid": "U1", "l_linkid": "G1"}),
             Feature(shapely.LineString([(650, 1), (690, 1)]), {"id": "d", "r_linkid": None, "l_linkid": None})]
    kept = u.filter_linked(lines, "surfaceLines", ("r_linkid", "l_linkid"))
    assert [f.props["id"] for f in kept] == ["c", "d"]
    lights = [Feature(shapely.Point(100, 0), {"id": "L1", "linkid": "T1"}),
              Feature(shapely.Point(650, 0), {"id": "L2", "linkid": "G1"})]
    assert [f.props["id"] for f in u.filter_linked(lights, "trafficLights")] == ["L2"]
    secs = u.filter_sections([Feature(shapely.box(500, -4, 600, 4), {"roadtype": "4"}),
                              Feature(shapely.box(600, -4, 700, 4), {"roadtype": "1"})])
    assert len(secs) == 1 and secs[0].props["roadtype"] == "1"
    rep = u.report()["counts"]
    assert rep["surfaceLines:removed"] == 2 and rep["trafficLights:removed"] == 1
    assert rep["carriageway:underpass:removed"] == 1 and rep["links:tunnel"] == 2


def test_centerline_inside_tunnel_is_clipped_but_crossing_road_is_kept():
    u = _twin_tunnel()
    along = Feature(shapely.LineString([(-50, 10), (250, 10)]), {"rdln": "4"})  # 쌍굴 사이 가운데 중심선
    cross = Feature(shapely.LineString([(100, -60), (100, 80)]), {"rdln": "2"})  # 산 위로 터널을 가로지르는 길
    over_underpass = Feature(shapely.LineString([(480, 0), (620, 0)]), {"rdln": "6"})  # 지하차도 위 지상 도로
    out = u.clip_centerlines([along, cross, over_underpass])
    assert len(out) == 3
    a = out[0].geom
    assert a.geom_type == "MultiLineString" and 90 < a.length < 100  # 터널 앞뒤 47 m씩만 남음
    assert not a.intersects(shapely.Point(100, 10).buffer(1))
    assert out[1].geom.equals(cross.geom) and out[2].geom.equals(over_underpass.geom)
    assert u.report()["counts"]["centerlines:clipped"] == 1


def _mountain(x, y):
    """터널(높이 100 m, x 0~400) 위의 산: 터널 끝에서 20 m 안은 터널 높이, 그 안쪽으로 오르다 60 m 높이에서 평평."""
    x = np.asarray(x, dtype=float)
    return 100.0 + np.clip(np.minimum(x, 400.0 - x) - 20.0, 0.0, 60.0)


def _deep_twin_tunnel():
    coords = {"T1": [(0, 0, 100), (400, 0, 100)], "T2": [(400, 20, 100), (0, 20, 100)]}
    links = [_link(k, "2", [c[:2] for c in v]) for k, v in coords.items()]
    return Underground(links, [], heights={k: [np.asarray(v, dtype=float)] for k, v in coords.items()})


def test_centerline_drifting_off_the_tunnel_is_removed_where_it_would_climb_the_mountain():
    """ADR-0022: 수치지형도 중심선이 터널 링크에서 20 m 벗어나 터널 범위 밖에 남으면 산 위에 그려진다 → 지운다.
    지운 선에 이어지지 않은 터널 위 산길과, 지형이 터널 높이와 비슷한 터널 끝 바깥은 남긴다."""
    drift = Feature(shapely.LineString([(-50, 10), (60, 10), (160, -20), (440, -20)]), {"rdln": "4"})
    trail = Feature(shapely.LineString([(100, 45), (300, 45)]), {"rdln": "1"})  # 굴에서 25 m 옆 산길 (이어지지 않음)
    old = _deep_twin_tunnel().clip_centerlines([drift, trail])
    u = _deep_twin_tunnel()
    out = u.clip_centerlines([drift, trail], ground=_mountain)
    assert old[0].geom.intersects(shapely.Point(250, -20).buffer(0.5))  # 지금까지는 산 위에 남았다
    kept = out[0].geom
    assert not kept.intersects(shapely.box(40, -25, 360, 15))  # 지형이 터널보다 10 m 넘게 높은 곳은 지움
    assert kept.intersects(shapely.Point(390, -20).buffer(0.5))  # 터널 입구 근처(지형이 터널 높이와 비슷)는 남김
    assert kept.intersects(shapely.Point(-40, 10).buffer(0.5)) and kept.intersects(shapely.Point(430, -20).buffer(0.5))
    assert out[1].geom.equals(trail.geom)
    c = u.report()["counts"]
    assert c["centerlines:offsetRemovedM"] > 230 and c["centerlines:clipped"] == 1
    assert "centerlines:offsetRemovedM" not in _deep_twin_tunnel().report()["counts"]


def test_narrow_road_is_not_taken_for_the_tunnel_road():
    """폭 6 m 미만 길은 터널 범위 규칙에 일부가 지워져도 거기서 이어 지우지 않는다 (터널 바로 위 좁은 길)."""
    line = shapely.LineString([(-50, 10), (60, 10), (160, -20), (440, -20)])
    narrow = _deep_twin_tunnel().clip_centerlines([Feature(line, {"rvwd": "3.0"})], ground=_mountain)
    assert narrow[0].geom.equals(_deep_twin_tunnel().clip_centerlines([Feature(line, {"rvwd": "3.0"})])[0].geom)
    wide = _deep_twin_tunnel().clip_centerlines([Feature(line, {"rvwd": "15.3"})], ground=_mountain)
    assert wide[0].geom.length < narrow[0].geom.length - 230


def test_offset_rule_needs_ground_and_heights():
    """지형이나 터널 높이를 모르면 예전 규칙 그대로 (지형 결측 NaN 도 지우지 않는다)."""
    drift = Feature(shapely.LineString([(-50, 10), (60, 10), (160, -20), (440, -20)]), {})
    base = _deep_twin_tunnel().clip_centerlines([drift])[0].geom
    missing = _deep_twin_tunnel().clip_centerlines([drift], ground=lambda x, y: np.full(np.shape(x), np.nan))
    assert missing[0].geom.equals(base)
    no_heights = _twin_tunnel()  # 높이 없는 터널 링크
    assert no_heights.clip_centerlines([drift], ground=_mountain)[0].geom.equals(
        _twin_tunnel().clip_centerlines([drift])[0].geom)
    assert "centerlines:offsetRemovedM" not in no_heights.report()["counts"]


def test_read_tunnel_heights(tmp_path):
    v = tmp_path / "vworld"
    v.mkdir()
    feats = [{"type": "Feature", "properties": {"ID": "T1", "ROADTYPE": "2"},
              "geometry": {"type": "LineString", "coordinates": [[0, 0, 100.5], [10, 0, 101.0]]}},
             {"type": "Feature", "properties": {"ID": "T1", "ROADTYPE": "2"},  # 같은 ID 는 앞의 것만
              "geometry": {"type": "LineString", "coordinates": [[0, 0, 1], [10, 0, 1]]}},
             {"type": "Feature", "properties": {"ID": "G1", "ROADTYPE": "1"},
              "geometry": {"type": "LineString", "coordinates": [[0, 0, 5], [10, 0, 5]]}},
             {"type": "Feature", "properties": {"ID": "T2", "ROADTYPE": 2.0},  # 높이 없는 선은 뺀다
              "geometry": {"type": "LineString", "coordinates": [[0, 0], [10, 0]]}}]
    (v / "a2.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    (v / "manifest.json").write_text(json.dumps({"files": [{"name": "a2.geojson", "role": "laneLinks",
                                                            "crs": "EPSG:5179"}]}), encoding="utf-8")
    h = read_tunnel_heights(tmp_path)
    assert list(h) == ["T1"] and np.allclose(h["T1"][0], [[0, 0, 100.5], [10, 0, 101.0]])
    assert read_tunnel_heights(tmp_path / "nothing") == {}


def test_tunnel_section_without_links_uses_its_long_axis():
    """이 동 자료에 터널 링크 없이 차도구간 면만 있어도 터널 안 중심선을 지운다 (갈현동·복정동·창곡동)."""
    u = Underground([], [Feature(shapely.box(0, -6, 150, 6), {"roadtype": "2"})])
    out = u.clip_centerlines([Feature(shapely.LineString([(-30, 0), (180, 0)]), {}),
                              Feature(shapely.LineString([(75, -40), (75, 40)]), {})])
    assert abs(out[0].geom.length - 54) < 0.01 and out[1].geom.length == 80  # 면 ±3 m 밖 27 m씩만 남음


def test_no_links_means_no_change():
    u = Underground([], [])
    feats = [Feature(shapely.LineString([(0, 0), (10, 0)]), {"linkid": "X"})]
    assert not u and u.filter_linked(feats, "x") is feats and u.clip_centerlines(feats) is feats


def _rec(order, pnu, use, ugrnd, name="", etc=""):
    return Record(order=order, pnu=pnu, dong="", dong_name="", height=0.0, floors=0, use=use, arch_area=0.0,
                  main=True, underground_floors=ugrnd, name=name, etc_use=etc)


def test_estimated_register_link_does_not_override_underground_name():
    """면적 대조로만 이은 대장(같은 필지의 다른 5층 건물)이 지상층이 있다고 해도 이름이 지하주차장이면 그리지 않는다."""
    p = "4113510300100040000"
    big = Record(order=0, pnu=p, dong="", dong_name="", height=17.0, floors=5, use="교육연구시설", arch_area=1000.0,
                 main=True)
    small = Record(order=1, pnu=p, dong="", dong_name="", height=6.0, floors=2, use="근린생활시설", arch_area=50.0,
                   main=False)
    feats = [Feature(shapely.box(0, 0, 90, 20), {"bd_mgt_sn": p + "000001", "buld_nm_dc": "대원지하주차장", "gro_flo_co": "0"}),
             Feature(shapely.box(100, 0, 106, 10), {"bd_mgt_sn": p + "000002", "gro_flo_co": "0"})]
    r = BuildingReader(source_id="t", floor_height=3.0, register=RegisterIndex(by_pnu={p: [big, small]}))
    out = r.read(feats, lambda g: g, lambda x, y: np.zeros(np.shape(x)))
    assert [b.key for b in out] == [p + "000002"] and [u["id"] for u in r.underground] == [p + "000001"]


def test_register_underground_parking_is_not_drawn():
    """대장이 지상 0층·지하만이고 주차장인 건물은 그리지 않는다. 대장 지상 0층이어도 주택은 그린다(입력 오류일 수 있음)."""
    p1, p2, p3 = "4113510300100010000", "4113510300100020000", "4113510300100030000"
    idx = RegisterIndex(by_pnu={p1: [_rec(0, p1, "자동차관련시설", 2, "어느공영주차장")],
                                p2: [_rec(1, p2, "다세대주택", 1)],
                                p3: [_rec(2, p3, "근린생활시설", 1, etc="노외주차장")]})
    feats = [Feature(shapely.box(0, 0, 40, 30), {"bd_mgt_sn": p1 + "000001", "buld_nm": "어느공영주차장", "gro_flo_co": "0"}),
             Feature(shapely.box(50, 0, 60, 10), {"bd_mgt_sn": p2 + "000001", "gro_flo_co": "0"}),
             Feature(shapely.box(80, 0, 90, 10), {"bd_mgt_sn": p3 + "000001"})]
    r = BuildingReader(source_id="t", floor_height=3.0, register=idx)
    out = r.read(feats, lambda g: g, lambda x, y: np.zeros(np.shape(x)))
    assert [b.key for b in out] == [p2 + "000001"]
    assert [u["id"] for u in r.underground] == [p1 + "000001", p3 + "000001"]
    assert r.underground[0]["reason"].startswith("건축물대장 지상 0층·지하 2층")
