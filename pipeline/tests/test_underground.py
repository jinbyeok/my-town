"""지하 도로 (ADR-0015): 터널·지하차도 안의 도로 자료는 그리지 않는다."""

import numpy as np
import shapely

from mytown_pipeline.buildings import BuildingReader
from mytown_pipeline.register import Record, RegisterIndex
from mytown_pipeline.sources import Feature
from mytown_pipeline.underground import Underground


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
