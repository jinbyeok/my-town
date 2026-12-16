"""건축물대장 표제부로 건물 높이 근거 잇기 (ADR-0009, ADR-0030). 합성 자료이며 실제 건물이 아니다."""

from __future__ import annotations

import json
from pathlib import Path

from mytown_pipeline.register import (
    RegisterIndex,
    _records,
    address_key,
    address_of_record,
    norm_dong,
    norm_name,
    pnu_of_building_id,
    pnu_of_record,
)

from .conftest import TEST_RAW, X0, Y0, fc, poly_feature, square
from .test_build import _build, _tiles
from mytown_pipeline.gltf import read_glb_json

P1 = "4113599900101230004"  # 시험동(41135-99900) 123-4번지
P2 = "4113599900101250000"


def rec(bun="0123", ji="0004", dong=" ", heit=0, floors=0, area=0, purpose="공동주택", gb="0", main="0", name="",
        road=""):
    return {"sigunguCd": "41135", "bjdongCd": "99900", "platGbCd": gb, "bun": bun, "ji": ji, "dongNm": dong,
            "heit": heit, "grndFlrCnt": floors, "archArea": area, "mainPurpsCdNm": purpose, "mainAtchGbCd": main,
            "bldNm": name, "newPlatPlc": f"경기도 성남시 분당구 {road} (시험동)" if road else " "}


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


def test_match_by_building_name_when_unique_on_both_sides():
    """탄천종합운동장처럼 도형이 경기장 전체를 덮어 면적 대조가 이웃 건물 대장과 잇던 경우를 이름으로 바로잡는다."""
    items = [rec(heit=29.76, floors=3, area=18422.43, name="주경기장"),
             rec(heit=9.0, floors=1, area=846.93, name="보조경기장"),
             rec(heit=35.0, floors=8, area=10214.96, name="체육회관")]
    feats = [("main", P1, "", 32883.5, "주경기장"), ("ball", P1, "", 16917.5, "보조경기장 "),
             ("hall", P1, "", 9844.9, "체육회관(본관)")]
    old = index(items).match([f[:4] for f in feats])  # 이름 없이: 야구장이 주경기장 대장과 이어지던 v1 결과
    assert old["ball"].record.name == "주경기장" and old["ball"].method == "area"
    idx = index(items)
    got = idx.match(feats)
    assert got["main"].record.height == 29.76 and got["main"].method == "building-name" and got["main"].exact
    assert got["hall"].record.name == "체육회관"
    # 야구장 도형(그라운드 전체)은 대장 건축면적(관람석)과 20배 달라 이름이 같아도 잇지 않는다 → 원자료 층수로
    assert "ball" not in got
    assert idx.counts["building-name"] == 2
    assert got["main"].describe() == "건축물대장 표제부 — 같은 필지에서 이름이 같은 건물로 연결"
    assert norm_name("주경기장 (관람석)") == norm_name("주경기장")


def test_building_name_needs_one_on_each_side_and_yields_to_dong_name():
    # 단지 이름을 함께 쓰는 도형 둘 → 이름으로 잇지 않고 면적 대조로
    idx = index([rec(heit=8, floors=2, area=500, name="무지개마을"), rec(heit=40, floors=15, area=900)])
    got = idx.match([("a", P1, "", 510.0, "무지개마을"), ("b", P1, "", 880.0, "무지개마을")])
    assert got["a"].method == got["b"].method == "area"
    # 대장 쪽 같은 이름 둘 → 잇지 않음
    idx = index([rec(heit=8, floors=2, area=500, name="상가"), rec(heit=9, floors=3, area=100, name="상가")])
    got = idx.match([("a", P1, "", 120.0, "상가"), ("b", P1, "", 9000.0, "")])
    assert got["a"].method == "area" and got["a"].record.height == 9
    # 대장 동 명칭이 다른 이름이면 건물명은 단지 이름(부속 건물 대장) → 잇지 않음
    idx = index([rec(dong="경비실", heit=0, floors=1, area=15.75, name="하이츠빌리지 101동"),
                 rec(dong="하이츠빌리지 101동", heit=18.57, floors=4, area=330.57)])
    got = idx.match([("a", P1, "", 392.0, "하이츠빌리지 101동")])
    assert got["a"].method != "building-name" and got["a"].record.height == 18.57
    # 동 명칭이 이름과 같으면 이음
    idx = index([rec(dong="그린하우스", heit=11.79, floors=2, area=137.46, name="그린하우스"), rec(heit=3, floors=1, area=200)])
    got = idx.match([("a", P1, "", 202.0, "그린하우스")])
    assert got["a"].method == "building-name" and got["a"].record.height == 11.79
    # 면적이 3배 넘게 다르면 잇지 않음 (유치원 235 m² ↔ 대장 7,621 m²)
    idx = index([rec(heit=0, floors=2, area=7621.49, name="유치원")])
    assert "a" not in idx.match([("a", P1, "", 235.0, "유치원")])
    # 동 명칭이 먼저
    idx = index([rec(dong="101동", heit=45, floors=15, area=600, name="별관"), rec(heit=7, floors=2, area=600, name="가동")])
    got = idx.match([("a", P1, "101동", 600.0, "가동")])
    assert got["a"].method == "dong-name" and got["a"].record.height == 45


def test_area_match_is_estimated_and_bounded():
    idx = index([rec(heit=10, floors=3, area=300), rec(heit=4, floors=1, area=30)])
    got = idx.match([("house", P1, "", 290.0), ("shed", P1, "", 33.0), ("tiny", P1, "", 5.0)])
    assert got["house"].record.height == 10 and got["house"].method == "area" and not got["house"].exact
    assert got["shed"].record.height == 4
    assert "tiny" not in got  # 면적이 2배 넘게 다르면 잇지 않는다


def test_road_address_keys_line_up():
    assert address_key("41135", "미금로", "45") == address_key("41135", "미금로 ", 45.0) == "41135|미금로|45"
    assert address_key("41135", "미금일로74번길", "13-1") == address_key("41135", "미금일로74번길", 13, "1") \
        == "41135|미금일로74번길|13-1"
    assert address_key("41135", "미금로", "45-0") == "41135|미금로|45"
    assert address_key("41135", "", "45") is None and address_key("41135", "미금로", "가45") is None
    assert address_key(None, "미금로", "45") is None
    assert address_of_record(rec(road="미금로 45")) == "41135|미금로|45"
    assert address_of_record(rec(road="미금일로74번길 13-1")) == "41135|미금일로74번길|13-1"
    assert address_of_record(rec(road="미금로 지하 45")) is None  # 지하 주소는 읽지 않는다
    assert address_of_record(rec()) is None


def test_match_by_road_address_when_lot_differs():
    """구미동 203-3(건물관리번호) ↔ 203-2(대장)처럼 지번이 다르고 도로명주소가 같은 건물 (ADR-0030)."""
    addr = "41135|미금로|45"
    idx = index([rec(ji="0002", dong="진도프라자", heit=26.45, floors=5, area=600, purpose="제2종근린생활시설",
                     road="미금로 45")])
    got = idx.match([("a", P1, "", 610.0, "", addr)])  # 건물 지번 123-4, 대장 123-2
    m = got["a"]
    assert m.record.height == 26.45 and m.method == "parcel-1to1" and m.via == "address" and m.exact
    assert m.describe() == "건축물대장 표제부 — 같은 도로명주소의 하나뿐인 건물(대장 지번 123-2)로 연결"
    assert idx.counts["address-1to1"] == 1 and idx.counts["parcel-1to1"] == 0
    assert idx.counts["noParcel"] == idx.counts["unmatched"] == 0
    # 주소가 없거나 다르면 잇지 않는다 (지금처럼 대장에 없는 필지)
    idx = index([rec(ji="0002", heit=26.45, floors=5, area=600, road="미금로 45")])
    got = idx.match([("a", P1, "", 610.0, "", None), ("b", P2, "", 610.0, "", "41135|미금로|47")])
    assert got == {} and idx.counts["noParcel"] == 2


def test_road_address_uses_only_register_buildings_left_over():
    # 필지 단계에서 이미 이어진 대장 건물은 주소 단계에서 다시 쓰지 않는다
    idx = index([rec(heit=12, floors=4, area=300, road="미금로 45")])
    got = idx.match([("a", P1, "", 300.0, "", "41135|미금로|45"), ("b", P2, "", 300.0, "", "41135|미금로|45")])
    assert got["a"].via == "parcel" and "b" not in got
    assert idx.counts["parcel-1to1"] == 1 and idx.counts["noParcel"] == 1
    # 필지에서 잇지 못한 건물(필지는 대장에 있음)도 주소로 다시 본다: 면적 대조 2배 한도 밖 → 주소 1:1 3배 한도 안
    idx = index([rec(heit=9, floors=3, area=100), rec(ji="0007", heit=30, floors=10, area=250, road="미금로 50")])
    got = idx.match([("a", P1, "", 230.0, "", "41135|미금로|50"), ("b", P1, "", 10.0, "", "41135|미금로|52")])
    assert got["a"].record.height == 30 and got["a"].via == "address"
    assert "b" not in got and idx.counts["unmatched"] == 1
    # 주소 무리 안에서도 같은 순서·한도: 동 명칭 → 1:1/면적(추정), 면적 3배 넘게 다르면 1:1도 잇지 않음
    idx = index([rec(ji="0001", dong="101동", heit=45, floors=15, area=600, road="미금로 60"),
                 rec(ji="0001", dong="102동", heit=60, floors=20, area=600, road="미금로 60"),
                 rec(ji="0002", heit=5, floors=1, area=1000, road="미금로 70")])
    got = idx.match([("x", P2, "102동", 600.0, "", "41135|미금로|60"), ("y", P2, "", 590.0, "", "41135|미금로|60"),
                     ("z", P2, "", 100.0, "", "41135|미금로|70")])
    assert got["x"].record.height == 60 and got["x"].method == "dong-name" and got["x"].via == "address"
    assert got["y"].record.height == 45 and got["y"].method == "parcel-1to1"
    assert "z" not in got
    assert idx.counts["address-dong-name"] == 1 and idx.counts["address-1to1"] == 1 and idx.counts["noParcel"] == 1


def test_sure_links_by_address_come_before_area_guesses_in_the_parcel():
    """까치마을처럼 단지 대장이 한 지번(63)에 있고 몇 동의 도형만 다른 지번(65)에 놓인 경우.

    필지 면적 대조(추정)가 먼저 돌면 상가동이 면적이 비슷한 410동(22층) 대장을 가져가고 410동 도형은 남은 상가 대장과
    이어진다. 주소의 동 명칭(확실)을 면적 대조보다 먼저 한다 (ADR-0030).
    """
    road = "미금일로 58"
    addr = "41135|미금일로|58"
    idx = index([rec(dong="410동", heit=69, floors=22, area=501.05, road=road),
                 rec(dong="근린상가동", heit=9.27, floors=2, area=430.02, road=road),
                 rec(dong="412동", heit=39.43, floors=11, area=300.24, road=road),
                 rec(dong="관리.노인정", heit=5.09, floors=1, area=241.11, road=road)])
    got = idx.match([("shop", P1, "상가동", 468.3, "까치마을", addr), ("office", P1, "노인정,관리사무소", 299.9, "까치마을", addr),
                     ("t410", P2, "410동", 501.9, "까치마을", addr), ("t412", P2, "412동", 312.4, "까치마을", addr)])
    assert got["t410"].record.height == 69 and got["t410"].method == "dong-name" and got["t410"].via == "address"
    assert got["t412"].record.height == 39.43 and got["t412"].via == "address"
    assert got["shop"].record.dong_name == "근린상가동" and got["shop"].method == "area" and got["shop"].via == "parcel"
    assert got["office"].record.dong_name == "관리.노인정" and not got["office"].exact
    assert idx.counts["address-dong-name"] == 2 and idx.counts["area"] == 2


def test_implausible_register_height_is_not_used():
    bad = _records([rec(heit=300, floors=2), rec(heit=3, floors=10), rec(heit=31.5, floors=10)])
    assert [r.height_ok() for r in bad] == [False, False, True]


def _add_register(repo: Path, items, third: dict | None = None) -> None:
    raw = repo / TEST_RAW
    vdir = raw / "vworld"
    (vdir / "LT_C_SPBD.geojson").write_text(json.dumps(fc([
        poly_feature(square(X0 + 50, Y0 + 50, 30, 20), {"BD_MGT_SN": P1 + "000001", "BULD_NM": "가동",
                                                         "BULD_NM_DC": "101동", "GRO_FLO_CO": "15"}),
        poly_feature(square(X0 + 200, Y0 + 120, 20, 20), {"BD_MGT_SN": P2 + "000002", "GRO_FLO_CO": None}),
        poly_feature(square(X0 + 260, Y0 + 200, 10, 10), {"BD_MGT_SN": "4113599900109990000000003",
                                                           "GRO_FLO_CO": None, **(third or {})}),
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


def test_build_links_register_by_road_address_when_lot_differs(repo: Path):
    """지번 999(건물관리번호)와 998(대장)이 다르고 도로명주소가 같은 건물 → 대장 높이, 출처 값 (ADR-0030)."""
    _add_register(repo, [
        rec(dong="101동", heit=47.3, floors=16, area=600, purpose="공동주택"),
        rec(bun="0998", ji="0000", heit=13.2, floors=4, area=110, purpose="제2종근린생활시설", road="시험로 7"),
    ], third={"RD_NM": "시험로", "BULD_NO": "7"})
    result = _build(repo)
    c = _features(result)["4113599900109990000000003"]
    assert c["heightM"]["value"] == 13.2 and c["heightM"]["basis"] == "source"
    assert "같은 도로명주소의 하나뿐인 건물(대장 지번 998)" in c["heightM"]["note"]
    assert c["floors"]["value"] == 4 and c["use"]["value"] == "제2종근린생활시설"
    match = result.report["buildings"]["register"]
    assert match["algorithm"] == "bldrgst-title-v3"
    assert match["match"]["address-1to1"] == 1 and match["match"]["noParcel"] == 1  # P2 건물(대장 없음)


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
