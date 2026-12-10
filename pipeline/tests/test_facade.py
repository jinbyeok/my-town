"""건물 창 배열 추정과 벽 속성 (ADR-0019). 창은 창 배열을 관찰한 건물에만 남긴다 (ADR-0024)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import shapely

from mytown_pipeline.buildings import (UNOBSERVED_FACADE_NOTE, WALL_WINDOWS, Building, BuildingReader, Facade,
                                       buildings_primitive, dong_number, facade_style, keep_observed_facades)
from mytown_pipeline.gltf import Material, Node, build_glb, read_glb_json
from mytown_pipeline.register import Record, RegisterIndex
from mytown_pipeline.roofs import FORMS_FILE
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


def test_dong_number_from_building_name():
    assert dong_number("101동") == 101 and dong_number(" 제 1101 동") == 1101 and dong_number("205") == 205
    assert dong_number("가동") == 0 and dong_number("상가동") == 0 and dong_number("0동") == 0
    assert dong_number(None, "102동") == 102, "앞 이름이 번호가 아니면 다음 이름"


def test_no_floor_evidence_means_no_windows():
    r, out = _read([Feature(shapely.box(0, 0, 10, 10), {"bd_mgt_sn": "A"}),
                    Feature(shapely.box(20, 0, 30, 10), {"bd_mgt_sn": "B", "gro_flo_co": "4"})])
    assert out["A"].facade is None
    assert out["A"].info["facade"] == {"value": None, "basis": "missing", "note": "층수 정보 없음"}
    b = out["B"].info["facade"]
    assert b["basis"] == "estimated" and b["value"]["floors"] == 4 and b["value"]["floorHeightM"] == 3.0
    assert b["value"]["style"] == "generic" and r.counts["facade_none"] == 1 and r.counts["facade_generic"] == 1


def test_apartment_bay_from_households_and_side_walls():
    """긴 판상형 아파트: 세대수로 창 간격을 정하고, 짧은 옆면(측벽)에는 창 대신 동 번호를 쓴다."""
    p = "4113510300100010000"
    rec = Record(order=0, pnu=p, dong="101", dong_name="101동", height=45.0, floors=15, use="공동주택", arch_area=840.0,
                 main=True, etc_use="공동주택(아파트)", households=90)
    _, out = _read([Feature(shapely.box(0, 0, 60, 14), {"bd_mgt_sn": p + "000001", "buld_nm_dc": "101동"})],
                   RegisterIndex(by_pnu={p: [rec]}))
    b = out[p + "000001"]
    f = b.info["facade"]
    # 층당 6세대, 긴 변 60 m → 세대 폭 10 m → 3칸, 칸 3.33 m
    assert f["value"] == {"style": "apartment", "floors": 15, "floorHeightM": 3.0, "bayM": 3.33, "storefront": False,
                          "sideLabel": 101}
    assert "세대수 90" in f["note"] and b.facade.slab_axis is not None

    prim = buildings_primitive([b], 0)
    wall, code = prim.attributes["_WALL"], prim.attributes["_FACADE"]
    walls = len(wall) - 4  # 지붕 4점 (상자)
    assert walls == 16 and np.all(code[:walls, 0] == 1) and np.all(code[:walls, 1] == 15)
    kind = code[:walls:4, 2]
    window = kind == 1
    ring = np.asarray(b.footprint.exterior.coords)
    edge_len = np.hypot(*np.diff(ring, axis=0).T)
    assert list(window) == list(edge_len > 30), "긴 면에만 창"
    assert np.all(kind[~window] == 2), "짧은 옆면은 동 번호를 쓰는 측벽"
    assert np.allclose(wall[1:walls:4][window, 0], np.rint(edge_len[window] / 3.33))  # 변 끝 = 칸 수
    assert np.allclose(wall[:walls:4][window, 0], 0)
    # 측벽 가로 좌표: 가운데 0, 층고(3 m) 단위 → 14 m 변은 −7/3 ~ +7/3
    assert np.allclose(wall[:walls:4][~window, 0], -7 / 3) and np.allclose(wall[1:walls:4][~window, 0], 7 / 3)
    lab = prim.attributes["_LABEL"]
    assert lab.dtype == np.uint16 and np.all(lab[:walls][np.repeat(~window, 4)] == 101)
    assert np.all(lab[:walls][np.repeat(window, 4)] == 0) and np.all(lab[walls:] == 0)
    # 세로는 기준면(평지 0 m)에서 층 단위: 바닥 −0.3 m, 지붕 45 m = 15층
    assert np.allclose(wall[0:walls:4, 1], -0.1) and np.allclose(wall[2:walls:4, 1], 15.0)
    assert np.all(wall[walls:] == 0) and np.all(code[walls:] == 0), "지붕에는 창이 없다"


def test_side_label_needs_room_and_floors():
    """동 번호는 측벽에 글자가 들어갈 폭이 있고 5층 이상일 때만 쓴다."""
    _, out = _read([Feature(shapely.box(0, 0, 40, 6), {"bd_mgt_sn": "N", "buld_nm_dc": "1101동", "gro_flo_co": "6",
                                                      "bdtyp_cd_nm": "공동주택"}),
                    Feature(shapely.box(100, 0, 140, 14), {"bd_mgt_sn": "L", "buld_nm_dc": "3동", "gro_flo_co": "4",
                                                          "bdtyp_cd_nm": "아파트"})])
    narrow = buildings_primitive([out["N"]], 0).attributes["_FACADE"]
    assert out["N"].info["facade"]["value"]["sideLabel"] == 1101
    assert set(narrow[:16:4, 2]) == {0, 1}, "6 m 측벽에는 네 자리 번호가 들어가지 않는다"
    assert out["L"].facade.label == 0 and "sideLabel" not in out["L"].info["facade"]["value"], "4층 아파트"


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
    assert "_LABEL" not in buildings_primitive([b], 0).attributes, "동 번호가 없으면 속성도 없음"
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


def test_keep_observed_facades_drops_estimated_windows_and_side_labels():
    """관찰 기록이 없는 건물은 창을 지우고 facade 를 missing 으로, 관찰한 건물은 창을 남기되 측벽 동 번호는 쓰지 않는다."""
    fac = Facade(style="apartment", floors=10, floor_h=2.8, bay=3.0, storefront=False, ground_z=0.0,
                 slab_axis=(1.0, 0.0), label=101)

    def make(key, x, facade, value):
        return Building(key=key, footprint=shapely.box(x, 0, x + 30, 10), base_z=0.0, top_z=28.0, color=(200, 200, 200),
                        info={"id": key, "facade": value}, facade=facade)

    seen = make("S", 0, replace(fac, observed=True),
                {"value": {"style": "apartment", "sideLabel": 101}, "basis": "estimated", "note": "n"})
    guess = make("G", 50, fac, {"value": {"style": "apartment", "sideLabel": 101}, "basis": "estimated"})
    none = make("N", 100, None, {"value": None, "basis": "missing", "note": "층수 정보 없음"})
    assert keep_observed_facades([seen, guess, none]) == 1
    assert guess.facade is None and guess.info["facade"] == {"value": None, "basis": "missing",
                                                            "note": UNOBSERVED_FACADE_NOTE}
    assert none.info["facade"]["note"] == "층수 정보 없음", "층수 근거가 없던 건물은 그 까닭 그대로"
    assert seen.facade.label == 0 and seen.info["facade"] == {"value": {"style": "apartment"}, "basis": "estimated",
                                                              "note": "n"}
    prim = buildings_primitive([seen, guess, none], 0)
    code, fid = prim.attributes["_FACADE"], prim.feature_ids
    assert (code[fid == 0, 2] == WALL_WINDOWS).any(), "관찰한 건물은 창 벽"
    assert not code[fid != 0].any(), "나머지는 민 벽"
    assert "_LABEL" not in prim.attributes
    assert buildings_primitive([guess, none], 0).attributes is None, "창을 그릴 건물이 없는 타일엔 속성이 없다"


def _facade_nodes(paths):
    found = []
    for path in paths:
        doc = read_glb_json(path.read_bytes())
        for node in doc["nodes"]:
            if node["name"].startswith("buildings"):
                found.append("_FACADE" in doc["meshes"][node["mesh"]]["primitives"][0]["attributes"])
    return found


def _infos(result):
    feats = {}
    for path in _tiles(result):
        for node in read_glb_json(path.read_bytes())["nodes"]:
            if node.get("extras", {}).get("kind") == "buildings":
                feats.update({f["id"]: f for f in node["extras"]["features"]})
    return feats


def test_build_draws_windows_only_on_observed_buildings(repo: Path):
    """보정 자료에 창 배열 관찰(복도 쪽·뒷면·세대 벽기둥)이 있는 건물만 창 속성을 넣는다 (ADR-0024). 근경·중간 타일에만."""
    plain = _build(repo, out="plain")
    assert not any(_facade_nodes(_tiles(plain))), "관찰 자료가 없으면 어느 타일에도 창 속성이 없다"
    feats = _infos(plain)
    assert feats["B2"]["facade"] == {"value": None, "basis": "missing", "note": UNOBSERVED_FACADE_NOTE}
    assert feats["B1"]["facade"]["note"] == "층수 정보 없음"
    assert not any("창 배열" in e for e in plain.report["estimates"])

    path = repo / "regions" / "test-dong" / FORMS_FILE
    path.parent.mkdir()
    path.write_text(json.dumps({"kind": "building-forms", "source": "test-viewer", "observedAt": "2026-12-10",
                                "basis": "estimated", "items": [{"id": "B2", "roof": "flat", "rear": "north"}]}),
                    encoding="utf-8")
    result = _build(repo, out="seen")
    assert any(_facade_nodes(_tiles(result))), "근경 건물에 창 속성"
    assert _facade_nodes([result.build_dir / "root.glb", result.build_dir / "far.glb"]) in ([], [False], [False, False])
    feats = _infos(result)
    assert feats["B2"]["facade"]["basis"] == "estimated" and "뒷면" in feats["B2"]["facade"]["note"]
    styles = result.report["buildings"]["facade"]["styles"]
    assert sum(styles.values()) == result.report["buildings"]["inRegion"] and styles["none"] == sum(styles.values()) - 1
    assert result.report["buildings"]["roofForms"]["appearance"]["windows"] == 1
    assert any("창 배열을 관찰한 1동만" in e for e in result.report["estimates"])
