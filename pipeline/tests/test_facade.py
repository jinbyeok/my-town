"""건물 창 배열 추정과 벽 속성 (ADR-0019)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely

from mytown_pipeline.buildings import BuildingReader, buildings_primitive, facade_style
from mytown_pipeline.gltf import Material, Node, build_glb, read_glb_json
from mytown_pipeline.register import Record, RegisterIndex
from mytown_pipeline.sources import Feature

from .test_build import _build, _tiles

def _read(feats, register=None):
    r = BuildingReader(source_id="t", floor_height=3.0, register=register)
    return r, {b.key: b for b in r.read(feats, lambda g: g, lambda x, y: np.zeros(np.shape(x)))}


def test_style_from_use_name():
    assert facade_style("공동주택", "공동주택(아파트)", 3) == "apartment"
    assert facade_style("공동주택", "다세대주택", 4) == "house"
    assert facade_style("공동주택", "", 15) == "apartment"
    assert facade_style("단독주택", "", 2) == "house"
    assert facade_style("업무시설", "", 10) == "office"
    assert facade_style("제1종근린생활시설", "", 3) == "shop"
    assert facade_style("교육연구시설", "", 4) == "generic"
    assert facade_style("창고시설", "", 1) is None
    assert facade_style("자동차관련시설", "", 5) is None
    # 브이월드 건물구분 코드('0' 지상)는 용도 이름이 아니다 → 용도 정보 없음
    assert facade_style("0", None, 3) == "generic"
    assert facade_style(None, None, 3) == "generic"


def test_no_floor_evidence_means_no_windows():
    r, out = _read([Feature(shapely.box(0, 0, 10, 10), {"bd_mgt_sn": "A"}),
                    Feature(shapely.box(20, 0, 30, 10), {"bd_mgt_sn": "B", "gro_flo_co": "4"})])
    assert out["A"].facade is None
    assert out["A"].info["facade"] == {"value": None, "basis": "missing", "note": "층수 정보 없음"}
    b = out["B"].info["facade"]
    assert b["basis"] == "estimated" and b["value"]["floors"] == 4 and b["value"]["floorHeightM"] == 3.0
    assert b["value"]["style"] == "generic" and r.counts["facade_none"] == 1 and r.counts["facade_generic"] == 1


def test_apartment_bay_from_households_and_side_walls():
    """긴 판상형 아파트: 세대수로 창 간격을 정하고, 짧은 옆면(측벽)에는 창을 그리지 않는다."""
    p = "4113510300100010000"
    rec = Record(order=0, pnu=p, dong="101", dong_name="101동", height=45.0, floors=15, use="공동주택", arch_area=720.0,
                 main=True, etc_use="공동주택(아파트)", households=90)
    _, out = _read([Feature(shapely.box(0, 0, 60, 12), {"bd_mgt_sn": p + "000001", "buld_nm_dc": "101동"})],
                   RegisterIndex(by_pnu={p: [rec]}))
    b = out[p + "000001"]
    f = b.info["facade"]
    # 층당 6세대, 긴 변 60 m → 세대 폭 10 m → 3칸, 칸 3.33 m
    assert f["value"] == {"style": "apartment", "floors": 15, "floorHeightM": 3.0, "bayM": 3.33, "storefront": False}
    assert "세대수 90" in f["note"] and b.facade.slab_axis is not None

    prim = buildings_primitive([b], 0)
    wall, code = prim.attributes["_WALL"], prim.attributes["_FACADE"]
    walls = len(wall) - 4  # 지붕 4점 (상자)
    assert walls == 16 and np.all(code[:walls, 0] == 1) and np.all(code[:walls, 1] == 15)
    window = code[:walls:4, 2].astype(bool)
    ring = np.asarray(b.footprint.exterior.coords)
    edge_len = np.hypot(*np.diff(ring, axis=0).T)
    assert list(window) == list(edge_len > 30), "긴 면에만 창, 짧은 옆면은 측벽"
    assert np.allclose(wall[1:walls:4][window, 0], np.rint(edge_len[window] / 3.33))  # 변 끝 = 칸 수
    assert np.allclose(wall[:walls:4, 0], 0) and np.allclose(wall[1:walls:4][~window, 0], 0)
    # 세로는 기준면(평지 0 m)에서 층 단위: 바닥 −0.3 m, 지붕 45 m = 15층
    assert np.allclose(wall[0:walls:4, 1], -0.1) and np.allclose(wall[2:walls:4, 1], 15.0)
    assert np.all(wall[walls:] == 0) and np.all(code[walls:] == 0), "지붕에는 창이 없다"


def test_shop_storefront_and_floor_height_limits():
    p = "4113510300100020000"
    recs = [Record(order=0, pnu=p, dong="", dong_name="", height=20.0, floors=4, use="제2종근린생활시설", arch_area=200.0,
                   main=True),
            Record(order=1, pnu=p, dong="", dong_name="", height=5.0, floors=4, use="업무시설", arch_area=60.0, main=True)]
    _, out = _read([Feature(shapely.box(0, 0, 20, 10), {"bd_mgt_sn": p + "000001"}),
                    Feature(shapely.box(40, 0, 46, 10), {"bd_mgt_sn": p + "000002"})], RegisterIndex(by_pnu={p: recs}))
    shop = out[p + "000001"].info["facade"]["value"]
    assert shop["style"] == "shop" and shop["storefront"] and shop["floorHeightM"] == 5.0
    # 대장 높이가 층당 1.5 m 미만이면 대장 높이를 버리고 층수 × 3 m (ADR-0009) → 층고 3 m
    office = out[p + "000002"].info["facade"]["value"]
    assert office["style"] == "office" and office["floorHeightM"] == 3.0 and office["floors"] == 4


def test_short_edges_get_no_windows_and_far_levels_have_no_attributes():
    _, out = _read([Feature(shapely.Polygon([(0, 0), (20, 0), (20, 10), (1, 10), (0, 9)]),
                            {"bd_mgt_sn": "C", "gro_flo_co": "3"})])
    b = out["C"]
    code = buildings_primitive([b], 0).attributes["_FACADE"]
    assert list(code[:20:4, 2]) == [1, 1, 1, 0, 1], "칸 하나(3.4 m)가 안 되는 1.4 m 모서리는 민 벽"
    assert buildings_primitive([b], 0, facade=False).attributes is None
    _, none = _read([Feature(shapely.box(0, 0, 10, 10), {"bd_mgt_sn": "D"})])
    assert buildings_primitive(list(none.values()), 0).attributes is None, "창 그릴 건물이 없으면 속성도 없음"


def test_glb_writes_application_attributes():
    _, out = _read([Feature(shapely.box(0, 0, 20, 10), {"bd_mgt_sn": "E", "gro_flo_co": "2"})])
    prim = buildings_primitive(list(out.values()), 0)
    doc = read_glb_json(build_glb([Node("buildings", [prim])], [Material("buildings")]))
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    wall, code = doc["accessors"][attrs["_WALL"]], doc["accessors"][attrs["_FACADE"]]
    assert (wall["componentType"], wall["type"]) == (5126, "VEC2")
    assert (code["componentType"], code["type"]) == (5121, "VEC4") and "normalized" not in code
    assert wall["count"] == code["count"] == doc["accessors"][attrs["POSITION"]]["count"]


def test_build_puts_window_attributes_only_in_near_and_mid_tiles(repo: Path):
    result = _build(repo)

    def facade_nodes(paths):
        found = []
        for path in paths:
            doc = read_glb_json(path.read_bytes())
            for node in doc["nodes"]:
                if node["name"].startswith("buildings"):
                    found.append("_FACADE" in doc["meshes"][node["mesh"]]["primitives"][0]["attributes"])
        return found

    assert any(facade_nodes(_tiles(result))), "근경 건물에 창 속성"
    assert facade_nodes([result.build_dir / "root.glb", result.build_dir / "far.glb"]) in ([], [False], [False, False])
    styles = result.report["buildings"]["facade"]["styles"]
    assert sum(styles.values()) == result.report["buildings"]["inRegion"]
    assert any("창 배열" in e for e in result.report["estimates"])
