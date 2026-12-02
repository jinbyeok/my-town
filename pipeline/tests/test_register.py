"""건축물대장 표제부로 건물 높이 근거 잇기 (ADR-0009). 합성 자료이며 실제 건물이 아니다."""

from __future__ import annotations

import json
from pathlib import Path

from mytown_pipeline.register import (
    RegisterIndex,
    _records,
    norm_dong,
    pnu_of_building_id,
    pnu_of_record,
)

from .conftest import X0, Y0, fc, poly_feature, square
from .test_build import _build, _tiles
from mytown_pipeline.gltf import read_glb_json

P1 = "4113599900101230004"  # 시험동(41135-99900) 123-4번지
P2 = "4113599900101250000"


def rec(bun="0123", ji="0004", dong=" ", heit=0, floors=0, area=0, purpose="공동주택", gb="0", main="0"):
    return {"sigunguCd": "41135", "bjdongCd": "99900", "platGbCd": gb, "bun": bun, "ji": ji, "dongNm": dong,
            "heit": heit, "grndFlrCnt": floors, "archArea": area, "mainPurpsCdNm": purpose, "mainAtchGbCd": main}


def index(items) -> RegisterIndex:
    idx = RegisterIndex()
    for r in _records(items):
        idx.by_pnu.setdefault(r.pnu, []).append(r)
    return idx


def test_parcel_numbers_line_up():
    assert pnu_of_record(rec()) == P1
    assert pnu_of_record(rec(gb="1"))[10] == "2"  # 산
    assert pnu_of_record(rec(gb="2")) is None  # 블록 지번은 잇지 않는다
    assert pnu_of_building_id(P1 + "000123") == P1
    assert pnu_of_building_id("B1") is None
    assert norm_dong("106동") == norm_dong("106") == norm_dong("제106동") == "106"
    assert norm_dong("12동(부8)") == "12"


def test_match_by_dong_name_then_one_to_one_then_area():
    idx = index([
        rec(dong="101동", heit=45.2, floors=15, area=600),
        rec(dong="102동", heit=60.1, floors=20, area=600),
        rec(dong="상가동", heit=8.0, floors=2, area=900),
        rec(bun="0125", ji="0000", heit=7.1, floors=2, area=120),
    ])
    got = idx.match([
        ("a", P1, "101", 610.0),
        ("b", P1, "102동", 590.0),
        ("c", P1, "", 880.0),  # 이름 없음 → 남은 하나와 1:1
        ("d", P2, "", 118.0),
        ("e", "4113599900109990000", "", 50.0),  # 대장에 없는 필지
    ])
    assert got["a"].record.height == 45.2 and got["a"].method == "dong-name" and got["a"].exact
    assert got["b"].record.height == 60.1
    assert got["c"].method == "parcel-1to1" and got["c"].exact
    assert got["d"].method == "parcel-1to1"
    assert "e" not in got
    assert idx.counts["noParcel"] == 1


def test_area_match_is_estimated_and_bounded():
    idx = index([rec(heit=10, floors=3, area=300), rec(heit=4, floors=1, area=30)])
    got = idx.match([("house", P1, "", 290.0), ("shed", P1, "", 33.0), ("tiny", P1, "", 5.0)])
    assert got["house"].record.height == 10 and got["house"].method == "area" and not got["house"].exact
    assert got["shed"].record.height == 4
    assert "tiny" not in got  # 면적이 2배 넘게 다르면 잇지 않는다


def test_implausible_register_height_is_not_used():
    bad = _records([rec(heit=300, floors=2), rec(heit=3, floors=10), rec(heit=31.5, floors=10)])
    assert [r.height_ok() for r in bad] == [False, False, True]


def _add_register(repo: Path, items) -> None:
    raw = repo / "data" / "raw" / "test-dong"
    vdir = raw / "vworld"
    (vdir / "LT_C_SPBD.geojson").write_text(json.dumps(fc([
        poly_feature(square(X0 + 50, Y0 + 50, 30, 20), {"BD_MGT_SN": P1 + "000001", "BULD_NM": "가동",
                                                         "BULD_NM_DC": "101동", "GRO_FLO_CO": "15"}),
        poly_feature(square(X0 + 200, Y0 + 120, 20, 20), {"BD_MGT_SN": P2 + "000002", "GRO_FLO_CO": None}),
        poly_feature(square(X0 + 260, Y0 + 200, 10, 10), {"BD_MGT_SN": "4113599900109990000000003",
                                                           "GRO_FLO_CO": None}),
    ]), ensure_ascii=False), encoding="utf-8")
    rdir = raw / "building-register"
    rdir.mkdir()
    (rdir / "title.json").write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
    (rdir / "manifest.json").write_text(json.dumps({
        "region": "test-dong", "query": {"sigunguCd": "41135", "bjdongCd": "99900"}, "totalCount": len(items),
        "fetchedAt": "2026-12-02T00:00:00.000Z", "errors": []}), encoding="utf-8")


def _features(result) -> dict:
    feats = {}
    for path in _tiles(result):
        doc = read_glb_json(path.read_bytes())
        for node in doc["nodes"]:
            if node.get("extras", {}).get("kind") == "buildings":
                feats.update({f["id"]: f for f in node["extras"]["features"]})
    return feats


def test_build_uses_register_heights_and_credits_source(repo: Path):
    _add_register(repo, [
        rec(dong="101동", heit=47.3, floors=16, area=600, purpose="공동주택"),
        rec(bun="0125", ji="0000", heit=0, floors=3, area=400, purpose="제2종근린생활시설"),
    ])
    result = _build(repo)
    feats = _features(result)
    a = feats[P1 + "000001"]
    assert a["heightM"]["value"] == 47.3 and a["heightM"]["basis"] == "source"
    assert a["heightM"]["source"] == "molit-building-register"
    assert a["floors"]["value"] == 16 and a["use"]["value"] == "공동주택"
    b = feats[P2 + "000002"]
    assert b["heightM"]["basis"] == "estimated" and b["heightM"]["value"] == 9.0  # 대장 지상층수 3 × 3 m
    assert "대장 지상층수" in b["heightM"]["note"]
    c = feats["4113599900109990000000003"]
    assert "1층" in c["heightM"]["note"]

    rep = result.report["buildings"]
    assert (rep["heightRegister"], rep["heightEstimatedFromFloors"], rep["heightAssumedOneFloor"]) == (1, 1, 1)
    assert rep["register"]["match"]["dong-name"] == 1 and rep["register"]["match"]["noParcel"] == 1
    assert "building-register/test-dong/title.json" in result.report["rawFiles"]
    meta = json.loads((result.build_dir / "build.json").read_text(encoding="utf-8"))
    assert "molit-building-register" in {s["id"] for s in meta["sources"]}

    again = _build(repo, out="out2")
    assert again.build == result.build
    assert (again.build_dir / "build.json").read_bytes() == (result.build_dir / "build.json").read_bytes()


def test_old_dong_code_falls_back_to_the_dong_being_built(tmp_path: Path):
    from mytown_pipeline.register import BuildingRegister

    rdir = tmp_path / "raw" / "new-dong" / "building-register"
    rdir.mkdir(parents=True)
    (rdir / "title.json").write_text(json.dumps({"items": [rec(heit=20.5, floors=6)]}), encoding="utf-8")
    (rdir / "manifest.json").write_text(json.dumps({"query": {"sigunguCd": "41135", "bjdongCd": "99900"}}),
                                        encoding="utf-8")
    old = "4113510200" + P1[10:]  # 같은 지번, 옛 법정동 코드
    reg = BuildingRegister(tmp_path / "raw")
    idx = reg.load({"4113510200"}, fallback="4113599900")
    assert idx.alias == {"4113510200": "4113599900"}
    got = idx.match([("x", old, "", 0.0)])
    assert got["x"].record.height == 20.5 and idx.counts["codeAliased"] == 1
    assert not reg.load({"4113510200"}, fallback=None)  # 대신할 동이 없으면 잇지 않는다
