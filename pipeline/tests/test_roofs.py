"""건물 지붕 형태 보정 (ADR-0023)."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest
import shapely
from shapely.geometry.polygon import orient

from mytown_pipeline.buildings import BuildingReader, apply_forms, buildings_primitive
from mytown_pipeline.buildings import WALL_CORRIDOR, WALL_WINDOWS
from mytown_pipeline.roofs import (DEFAULT_PITCH_DEG, FORMS_FILE, Appearance, FormSet, RoofForm, load_forms, make_roof,
                                   roof_mesh, split_ring)
from mytown_pipeline.sources import Feature


def _forms(**forms) -> FormSet:
    return FormSet(source="test-viewer", observed_at="2026-12-09", forms=forms, file_hash="0", unresolved=0)


def _read(feats):
    r = BuildingReader(source_id="t", floor_height=3.0)
    return {b.key: b for b in r.read(feats, lambda g: g, lambda x, y: np.zeros(np.shape(x)))}


def _projected_area(v, t):
    a, b, c = v[t[0::3], :2], v[t[1::3], :2], v[t[2::3], :2]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    return cross


def _box(x0, y0, x1, y1):
    return orient(shapely.box(x0, y0, x1, y1), sign=1.0)


def test_hip_roof_on_rectangle():
    """10 × 6 m 모임지붕: 네 면, 처마는 네 귀, 마루는 가운데 4 m, 최고점 = 건물 높이."""
    poly = _box(0, 0, 10, 6)
    roof, why = make_roof(RoofForm("hip", rise=1.5), poly, height=9.0, top_z=19.0)
    assert why is None and roof.eave_z == 17.5 and roof.horizontal == 3.0
    assert len(roof.faces()) == 4, "가운데 평면 없음 (마루까지)"
    v, n, t = roof_mesh(poly, roof)
    cross = _projected_area(v, t)
    assert np.all(cross > -1e-9), "위에서 보아 반시계 (위를 향함)"
    assert math.isclose(cross.sum() / 2, 60.0, rel_tol=1e-9), "지붕 조각이 도형을 빈틈없이 덮음"
    assert np.all(n[:, 2] > 0) and math.isclose(v[:, 2].max(), 19.0) and math.isclose(v[:, 2].min(), 17.5)
    ridge = v[np.isclose(v[:, 2], 19.0)]
    assert np.allclose(sorted(set(np.round(ridge[:, 0], 6))), [3.0, 7.0]) and np.allclose(ridge[:, 1], 3.0)
    # 정점 높이 = 지붕 함수 (벽 윗선과 같은 함수)
    assert np.allclose(v[:, 2], roof.wall_top(v[:, :2]))


def test_gable_walls_follow_roof():
    """맞배지붕: 마루가 긴 축과 나란하고, 짧은 옆면 벽 윗선이 박공(삼각형)이 된다."""
    poly = _box(0, 0, 10, 6)
    roof, _ = make_roof(RoofForm("gable"), poly, height=9.0, top_z=9.0)
    assert math.isclose(roof.rise, math.tan(math.radians(DEFAULT_PITCH_DEG)) * 3.0), "rise 없으면 기본 기울기"
    ring = split_ring(np.asarray(poly.exterior.coords), roof)
    assert len(ring) == 7, "짧은 두 변 가운데에 꼭짓점이 들어감"
    top = roof.wall_top(ring)
    mid = np.isclose(ring[:, 1], 3.0)
    assert mid.sum() == 2 and np.allclose(top[mid], 9.0) and np.allclose(top[~mid], 9.0 - roof.rise)
    short = make_roof(RoofForm("gable", ridge="short"), poly, height=9.0, top_z=9.0)[0]
    assert math.isclose(short.horizontal, 5.0) and math.isclose(float(short.wall_top(np.array([[5.0, 0.0]]))[0]), 9.0)


def test_hip_flat_top_and_pitched_band():
    poly = _box(0, 0, 20, 12)
    flat_top, _ = make_roof(RoofForm("hip-flat-top", rise=2.0, run=3.0), poly, height=12.0, top_z=12.0)
    faces = flat_top.faces()
    assert len(faces) == 5 and faces[-1][1] == (12.0, 0.0, 0.0), "가운데 평면 = 최고점"
    v, _, t = roof_mesh(poly, flat_top)
    assert math.isclose(_projected_area(v, t).sum() / 2, 240.0, rel_tol=1e-9)

    band, _ = make_roof(RoofForm("pitched-band"), poly, height=30.0, top_z=30.0)
    assert band.flat_z == 28.5 and band.eave_z == 27.0 and band.horizontal == 2.5
    v, n, t = roof_mesh(poly, band)
    inner = np.isclose(n[:, 2], 0.0)
    assert inner.sum() == 16, "띠 안쪽으로 내려가는 벽 네 개"
    # 안쪽 벽은 평지붕 쪽(가운데)을 바라본다
    centroid = np.array([10.0, 6.0])
    walls = v[inner][:, :2] - centroid
    assert np.all(np.einsum("ij,ij->i", walls, n[inner][:, :2]) < 0)
    assert math.isclose(v[:, 2].max(), 30.0) and math.isclose(v[:, 2].min(), 27.0)


def test_footprint_far_from_rectangle_stays_flat():
    ell = orient(shapely.Polygon([(0, 0), (12, 0), (12, 4), (4, 4), (4, 12), (0, 12)]), sign=1.0)
    roof, why = make_roof(RoofForm("hip"), ell, height=9.0, top_z=9.0)
    assert roof is None and "사각형에서 많이 벗어남" in why
    assert make_roof(RoofForm("flat"), _box(0, 0, 5, 5), 9.0, 9.0) == (None, None)


def test_apply_forms_sets_info_windows_and_report():
    out = _read([Feature(shapely.box(0, 0, 12, 8), {"bd_mgt_sn": "A", "gro_flo_co": "3", "height": "12.0",
                                                    "bdtyp_cd_nm": "공동주택"}),
                 Feature(shapely.box(20, 0, 30, 10), {"bd_mgt_sn": "B", "gro_flo_co": "2"}),
                 Feature(shapely.Polygon([(40, 0), (52, 0), (52, 4), (44, 4), (44, 12), (40, 12)]),
                         {"bd_mgt_sn": "C", "gro_flo_co": "2"})])
    bs = [out[k] for k in sorted(out)]
    rep = apply_forms(bs, _forms(A=RoofForm("hip", rise=2.4), B=RoofForm("flat"), C=RoofForm("gable"),
                                 Z=RoofForm("hip")))
    a, b, c = out["A"], out["B"], out["C"]
    assert a.roof is not None and b.roof is None and c.roof is None
    assert a.info["form"] == {"value": {"roof": "hip", "riseM": 2.4}, "basis": "estimated", "source": "test-viewer",
                              "note": "관찰 2026-12-09, 잰 값 rise, 최고점 = 건물 높이, 최소 외접 사각형 기준"}
    assert a.info["heightM"]["value"] == 12.0 and a.top_z == 12.0, "높이는 바꾸지 않음"
    # 처마 9.6 m ÷ 3층 = 층고 3.2 m, 창은 처마 아래 3개 층
    assert a.facade.floor_h == 3.2 and a.facade.floors == 3
    assert not a.facade.observed, "지붕만 관찰한 건물은 창 배열 관찰이 아님 (ADR-0024)"
    assert a.info["facade"]["value"]["floorHeightM"] == 3.2 and "처마" in a.info["facade"]["note"]
    assert b.info["form"]["value"] == {"roof": "flat", "riseM": 0.0}
    assert c.info["form"]["value"] == {"roof": "flat", "riseM": 0.0} and "평지붕으로 그림" in c.info["form"]["note"]
    assert rep["applied"] == {"flat": 2, "hip": 1} and rep["notInRegion"] == ["Z"]
    assert [x["id"] for x in rep["flatFallback"]] == ["C"]
    assert apply_forms(bs, None) == {"available": False}

    prim = buildings_primitive([a], 0)
    pos = prim.positions
    assert math.isclose(pos[:, 2].max(), 12.0)
    wall = prim.attributes["_WALL"]
    tops = np.isclose(pos[:, 2], a.roof.wall_top(pos[:, :2])) & (pos[:, 2] > 1.0)
    # 벽 윗선의 층 좌표 = 정점 높이 ÷ 층고 (박공·경사 부분은 창 층 수 3 위)
    walls = prim.attributes["_FACADE"][:, 0] > 0
    assert np.allclose(wall[walls & tops, 1], pos[walls & tops, 2] / 3.2, atol=1e-5)
    # 같은 입력이면 같은 메시 (AG-05)
    again = buildings_primitive([a], 0)
    assert pos.tobytes() == again.positions.tobytes() and prim.indices.tobytes() == again.indices.tobytes()


def test_load_forms(tmp_path):
    assert load_forms(tmp_path) is None
    path = tmp_path / FORMS_FILE
    path.parent.mkdir()
    doc = {"kind": "building-forms", "source": "v", "observedAt": "2026-12-09", "basis": "estimated",
           "items": [{"id": "A", "roof": "hip", "riseM": 1.9}, {"label": "ID 모름", "roof": "flat"},
                     {"id": "B", "roof": "gable", "ridge": "short"}]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    fs = load_forms(tmp_path)
    assert fs.forms == {"A": RoofForm("hip", rise=1.9), "B": RoofForm("gable", ridge="short")}
    assert fs.unresolved == 1 and fs.report()["items"] == 2
    h = fs.file_hash
    path.write_bytes(json.dumps(doc).replace("\n", "\r\n").encode())
    assert load_forms(tmp_path).file_hash == h
    for bad in ({"roof": "dome"}, {"roof": "hip", "riseM": -1}, {"roof": "gable", "ridge": "x"}):
        path.write_text(json.dumps({**doc, "items": [{"id": "A", **bad}]}), encoding="utf-8")
        with pytest.raises(ValueError):
            load_forms(tmp_path)
    path.write_text(json.dumps({**doc, "basis": "source"}), encoding="utf-8")
    with pytest.raises(ValueError, match="estimated"):
        load_forms(tmp_path)
    path.write_text(json.dumps({**doc, "items": [{"id": "A", "roof": "hip"}] * 2}), encoding="utf-8")
    with pytest.raises(ValueError, match="두 번"):
        load_forms(tmp_path)


def test_load_forms_appearance(tmp_path):
    """외관 관찰 (ADR-0023): 복도 쪽 방위와 #rrggbb 색. 틀리면 제작을 멈춘다."""
    path = tmp_path / FORMS_FILE
    path.parent.mkdir()
    doc = {"kind": "building-forms", "source": "v", "observedAt": "2026-12-09", "basis": "estimated",
           "items": [{"id": "A", "roof": "pitched-band", "corridor": "north",
                      "colors": {"wall": "#E6E3DC", "roof": "#9a5446", "roofTop": "#74865e"}},
                     {"id": "B", "roof": "flat"}]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    fs = load_forms(tmp_path)
    app = fs.forms["A"].appearance
    assert app == Appearance(corridor="north", wall=(230, 227, 220), roof=(154, 84, 70), roof_top=(116, 134, 94))
    assert app.value() == {"corridor": "north", "colors": {"wall": "#e6e3dc", "roof": "#9a5446", "roofTop": "#74865e"}}
    assert fs.forms["B"].appearance is None
    for bad, msg in (({"corridor": "up"}, "corridor"), ({"colors": {"wall": "white"}}, "#rrggbb"),
                     ({"colors": {"door": "#000000"}}, "모르는 키")):
        path.write_text(json.dumps({**doc, "items": [{"id": "A", "roof": "flat", **bad}]}), encoding="utf-8")
        with pytest.raises(ValueError, match=msg):
            load_forms(tmp_path)


def test_apply_forms_corridor_walls_and_colors():
    """복도식 공동주택: 복도 쪽 긴 벽은 벽 종류 3(복도 띠), 반대쪽은 창. 관찰 색은 외벽·경사면·평평한 면에 (ADR-0023)."""
    out = _read([Feature(shapely.box(0, 0, 40, 10), {"bd_mgt_sn": "A", "gro_flo_co": "10", "height": "30.0",
                                                     "bdtyp_cd_nm": "공동주택"}),
                 Feature(shapely.box(60, 0, 70, 10), {"bd_mgt_sn": "B", "gro_flo_co": "2", "height": "6.0"})])
    a, b = out["A"], out["B"]
    app = Appearance(corridor="north", wall=(230, 227, 220), roof=(154, 84, 70), roof_top=(116, 134, 94))
    rep = apply_forms([a, b], _forms(A=RoofForm("pitched-band", appearance=app), B=RoofForm("flat")))
    assert a.facade.corridor == (0.0, 1.0) and a.facade.observed
    assert b.facade is None or (b.facade.corridor is None and not b.facade.observed)
    assert rep["appearance"] == {"windows": 1, "corridor": 1, "colors": 1, "rear": 0, "piers": 0,
                                 "piersWithoutUnit": [], "faces": 0, "facesWithoutFacade": []}
    assert a.info["form"]["value"]["corridor"] == "north" and a.info["form"]["value"]["colors"]["roofTop"] == "#74865e"
    assert "외관(복도 쪽·색)" in a.info["form"]["note"] and "복도식" in a.info["facade"]["note"]
    assert "corridor" not in b.info["form"]["value"]

    prim = buildings_primitive([a], 0)
    pos, nor, kind = prim.positions, prim.normals, prim.attributes["_FACADE"][:, 2]
    walls = np.abs(nor[:, 2]) < 1e-9
    outer = walls & (np.abs(pos[:, 1] - 10.0) < 1e-6) & (nor[:, 1] > 0.99)  # 북쪽 바깥 벽
    south = walls & (np.abs(pos[:, 1]) < 1e-6) & (nor[:, 1] < -0.99)
    assert outer.any() and (kind[outer] == WALL_CORRIDOR).all()
    assert south.any() and (kind[south] == WALL_WINDOWS).all()
    assert (kind != WALL_CORRIDOR)[nor[:, 0] != 0].all(), "측벽·동서 벽은 복도가 아님"
    col = prim.colors[:, :3]
    roof_part = np.zeros(len(pos), dtype=bool)
    roof_part[-len(roof_mesh(orient(a.footprint, sign=1.0), a.roof)[0]):] = True
    flat_top = roof_part & (nor[:, 2] > 0.999)
    assert (col[outer] == (230, 227, 220)).all(), "외벽 색"
    assert (col[flat_top] == (116, 134, 94)).all() and (col[roof_part & ~flat_top] == (154, 84, 70)).all()
    # 관찰 기록이 없는 건물은 용도별 기본색 그대로
    plain = buildings_primitive([b], 0)
    side = np.abs(plain.normals[:, 2]) < 1e-9
    assert (plain.colors[side, :3] == np.array(b.color, dtype=np.uint8)).all()
    assert (plain.colors[~side, :3] == (np.array(b.color) * 0.9).astype(np.uint8)).all()


def test_repo_corrections_are_valid():
    """저장소의 지역 보정 자료는 모두 형식에 맞는다."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "regions"
    found = 0
    for region in sorted(p for p in root.iterdir() if (p / FORMS_FILE).exists()):
        fs = load_forms(region)
        assert fs.forms and fs.observed_at
        found += 1
    assert found >= 1


def test_build_applies_region_corrections(repo):
    """지역 보정 자료: 입력 해시에 들어가고(바뀌면 새 빌드), 건물 정보·보고서에 남고, 같은 입력이면 같은 산출물."""
    from .test_build import _build, _glb_arrays, _tiles

    plain = _build(repo, out="plain")
    assert plain.report["buildings"]["roofForms"] == {"available": False}
    path = repo / "regions" / "test-dong" / FORMS_FILE
    path.parent.mkdir()
    path.write_text(json.dumps({"kind": "building-forms", "source": "test-viewer", "observedAt": "2026-12-09",
                                "basis": "estimated", "items": [{"id": "B2", "roof": "gable"},
                                                                {"id": "OUT", "roof": "hip"}]}), encoding="utf-8")
    a = _build(repo, out="a")
    b = _build(repo, out="b")
    assert a.build != plain.build and a.build == b.build and a.files == b.files
    rep = a.report["buildings"]["roofForms"]
    assert rep["applied"] == {"gable": 1} and rep["notInRegion"] == ["OUT"], "다른 동 건물은 적용하지 않고 알림"
    assert a.report["rawFiles"][FORMS_FILE] == load_forms(repo / "regions" / "test-dong").file_hash
    assert any("건물 지붕" in e for e in a.report["estimates"])
    feats, top = {}, -math.inf
    for p in _tiles(a):
        doc, arrays = _glb_arrays(p.read_bytes())
        for node in doc["nodes"]:
            if node.get("extras", {}).get("kind") == "buildings":
                feats.update({f["id"]: f for f in node["extras"]["features"]})
                top = max(top, float(arrays["buildings"][0][:, 2].max()))
    assert feats["B2"]["form"]["value"]["roof"] == "gable" and feats["B2"]["form"]["basis"] == "estimated"
    assert "form" not in feats["B1"], "관찰 기록이 없는 건물에는 형태 값을 넣지 않음"
    plain_top = max(float(_glb_arrays(p.read_bytes())[1]["buildings"][0][:, 2].max()) for p in _tiles(plain)
                    if "buildings" in _glb_arrays(p.read_bytes())[1])
    assert math.isclose(top, plain_top, abs_tol=1e-3), "최고점(건물 높이)은 그대로"


def test_rear_and_balcony_piers(tmp_path):
    """계단식 뒷면(ADR-0023): 북쪽 긴 벽은 작은 창 양식. 세대 벽기둥: 발코니 면을 세대 폭으로 나눠 세대마다 같은 칸 수,
    넷째 값 = 세대당 칸 수 + 1. 복도식과 뒷면을 함께 적으면 제작을 멈춘다."""
    from dataclasses import replace
    from mytown_pipeline.buildings import FACADE_STYLES, PIER_CODE_OFFSET, REAR_STYLE, Building, Facade
    fac = Facade(style="apartment", floors=10, floor_h=2.8, bay=3.0, storefront=False, ground_z=0.0,
                 slab_axis=(1.0, 0.0), unit_m=7.5, unit_cells=2)
    b = Building(key="A", footprint=_box(0, 0, 30, 10), info={"id": "A", "heightM": {"value": 28.0},
                 "floors": {"value": 10}, "facade": {"value": {}, "basis": "estimated"}},
                 base_z=0.0, top_z=28.0, color=(200, 200, 200), facade=fac)
    rep = apply_forms([b], _forms(A=RoofForm("flat", appearance=Appearance(rear="north", piers=True))))
    assert rep["appearance"]["rear"] == 1 and rep["appearance"]["piers"] == 1
    assert b.facade.rear == (0.0, 1.0) and b.facade.piers and b.facade.observed
    assert b.info["form"]["value"]["rear"] == "north" and b.info["form"]["value"]["balconyPiers"] is True
    prim = buildings_primitive([b], material=0)
    code, wall, pos, nor = prim.attributes["_FACADE"], prim.attributes["_WALL"], prim.positions, prim.normals
    south = (nor[:, 1] < -0.9) & (code[:, 2] == WALL_WINDOWS)
    north = (nor[:, 1] > 0.9) & (code[:, 2] == WALL_WINDOWS)
    assert np.all(code[north, 0] == FACADE_STYLES.index(REAR_STYLE) + 1) and np.all(code[north, 3] == 0)
    assert np.all(code[south, 0] == 1) and np.all(code[south, 3] == 2 + PIER_CODE_OFFSET)
    assert wall[south, 0].max() == 8.0, "30 m ÷ 세대 폭 7.5 m = 4세대 × 2칸"
    p = tmp_path / FORMS_FILE
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"kind": "building-forms", "source": "v", "observedAt": "d", "basis": "estimated",
                             "items": [{"id": "A", "roof": "flat", "corridor": "north", "rear": "south"}]}),
                 encoding="utf-8")
    with pytest.raises(ValueError, match="함께"):
        load_forms(tmp_path)


def _tower(poly, households=60, floors=15):
    """길이가 폭의 2.5배가 안 되는 아파트 한 동 (대장: 15층, 층당 4세대)."""
    from mytown_pipeline.register import Record, RegisterIndex
    p = "4113511400102110000"
    rec = Record(order=0, pnu=p, dong="110", dong_name="110동", height=45.0, floors=floors, use="공동주택",
                 arch_area=float(poly.area), main=True, etc_use="공동주택(아파트)", households=households)
    r = BuildingReader(source_id="t", floor_height=3.0, register=RegisterIndex(by_pnu={p: [rec]}))
    return r.read([Feature(poly, {"bd_mgt_sn": p + "000001", "buld_nm_dc": "110동"})], lambda g: g,
                  lambda x, y: np.zeros(np.shape(x)))[0]


def _wall_kinds(b):
    """벽 변마다 (바깥 법선, 길이, 벽 종류, 양식, 넷째 값). 벽 정점은 변마다 4개 — 아래 시작·아래 끝·위 끝·위 시작."""
    prim = buildings_primitive([b], 0)
    code, pos, nor = prim.attributes["_FACADE"], prim.positions, prim.normals
    n = len(np.asarray(orient(b.footprint, sign=1.0).exterior.coords)) - 1
    rows = slice(0, 4 * n, 4)
    length = np.hypot(*(pos[1:4 * n:4, :2] - pos[rows, :2]).T)
    return nor[rows, :2], length, code[rows, 2], code[rows, 0], code[rows, 3]


def test_observed_building_has_blank_end_walls_whatever_its_aspect():
    """창 배열을 관찰한 건물은 관찰한 두 면에만 창을 그린다 (ADR-0027).

    무지개마을 110동처럼 길이가 폭의 2.5배가 안 되는 동은 판상형 기준(ADR-0019)에 들지 않아 끝 벽에도 창이 그려졌다.
    """
    from mytown_pipeline.buildings import FACADE_STYLES, OBSERVED_FACES_NOTE, PIER_CODE_OFFSET, REAR_STYLE, WALL_BLANK
    b = _tower(_box(0, 0, 28, 14))
    # 관찰 전(층수·용도 추정): 판상형이 아니라 네 벽 모두 창, 세대 폭 = 둘레의 절반 42 m ÷ 4세대
    assert b.facade.slab_axis is None and b.facade.unit_m == 10.5
    assert (_wall_kinds(b)[2] == WALL_WINDOWS).all()

    apply_forms([b], _forms(**{b.key: RoofForm("flat", appearance=Appearance(rear="north", piers=True))}))
    normal, length, kind, style, extra = _wall_kinds(b)
    ends = np.abs(normal[:, 0]) > 0.9
    assert ends.sum() == 2 and (kind[ends] == WALL_BLANK).all(), "동·서 끝 벽은 민 벽"
    north, south = normal[:, 1] > 0.9, normal[:, 1] < -0.9
    assert (kind[north | south] == WALL_WINDOWS).all()
    assert (style[north] == FACADE_STYLES.index(REAR_STYLE) + 1).all(), "북쪽 긴 면은 뒷면 작은 창"
    # 세대 폭 = 긴 면 28 m ÷ 층당 4세대 = 7 m → 2칸. 끝 벽 길이를 빼므로 벽기둥이 세대 경계에 선다
    assert b.facade.unit_m == 7.0 and b.facade.unit_cells == 2 and b.facade.bay == 3.5
    assert (extra[south] == 2 + PIER_CODE_OFFSET).all()
    fv = b.info["facade"]
    assert fv["basis"] == "estimated" and fv["value"]["bayM"] == 3.5
    assert "세대 폭 약 7.0 m를 2칸으로" in fv["note"] and OBSERVED_FACES_NOTE in fv["note"]
    assert "10.5" not in fv["note"], "둘레로 계산한 세대 폭 note 는 남지 않는다"

    # 긴 판상형(장단비 2.5 이상)은 이미 끝 벽이 민 벽이라 값이 그대로다
    slab = _tower(_box(0, 0, 56, 14))
    before, note = slab.facade, slab.info["facade"]["note"]
    apply_forms([slab], _forms(**{slab.key: RoofForm("flat", appearance=Appearance(rear="north"))}))
    assert slab.facade.slab_axis == before.slab_axis and slab.facade.unit_m == before.unit_m
    assert OBSERVED_FACES_NOTE not in slab.info["facade"]["note"] and slab.info["facade"]["note"].startswith(note)


def test_observed_end_wall_of_tilted_building_gets_no_rear_windows():
    """45° 기운 동은 북서 긴 벽을 'north'로 적는다. 맞닿은 북동 끝 벽도 'north'와 60° 안쪽이지만 끝 벽이라 민 벽이다."""
    from shapely import affinity
    from mytown_pipeline.buildings import FACADE_STYLES, REAR_STYLE, WALL_BLANK
    b = _tower(orient(affinity.rotate(shapely.box(0, 0, 28, 14), 45, origin=(0, 0)), sign=1.0))
    apply_forms([b], _forms(**{b.key: RoofForm("flat", appearance=Appearance(rear="north", piers=True))}))
    normal, length, kind, style, _ = _wall_kinds(b)
    long_walls = length > 20
    assert long_walls.sum() == 2 and (kind[long_walls] == WALL_WINDOWS).all()
    assert (kind[~long_walls] == WALL_BLANK).all(), "끝 벽 둘은 민 벽 (뒷면 작은 창이 붙지 않는다)"
    rear = style == FACADE_STYLES.index(REAR_STYLE) + 1
    assert rear.sum() == 1 and normal[rear][0] @ np.array([-1.0, 1.0]) > 1.4, "북서쪽 긴 면만 뒷면"


def test_observed_direction_picks_the_faces_when_it_runs_along_the_long_axis():
    """관찰한 방위가 긴 축 쪽이면 그 방위를 보는 짧은 변 쪽이 앞·뒤 면이다 (정사각형에 가까운 탑상형)."""
    from mytown_pipeline.buildings import WALL_BLANK
    b = _tower(_box(0, 0, 20, 24))  # 긴 축이 남북, 뒷면은 북쪽
    apply_forms([b], _forms(**{b.key: RoofForm("flat", appearance=Appearance(rear="north"))}))
    normal, _, kind, _, _ = _wall_kinds(b)
    faces = np.abs(normal[:, 1]) > 0.9
    assert (kind[faces] == WALL_WINDOWS).all() and (kind[~faces] == WALL_BLANK).all()
    assert b.facade.unit_m == 5.0, "세대 폭 = 앞·뒤 면 20 m ÷ 층당 4세대"
    # 방위를 적지 않았으면(세대 벽기둥만) 긴 축이 두 면의 축이다
    c = _tower(_box(0, 0, 20, 24))
    apply_forms([c], _forms(**{c.key: RoofForm("flat", appearance=Appearance(piers=True))}))
    normal, _, kind, _, _ = _wall_kinds(c)
    assert (kind[np.abs(normal[:, 0]) > 0.9] == WALL_WINDOWS).all() and (kind[np.abs(normal[:, 1]) > 0.9] == WALL_BLANK).all()


def test_window_faces_on_non_apartment_buildings(tmp_path):
    """아파트가 아닌 건물은 창이 보이는 면(windows, 여덟 갈래)에만 창을 그린다 (ADR-0028).

    양식(windowStyle)·1층 상점 유리면(storefront)은 관찰 값이 있으면 그것, 없으면 주용도 기준. 형식이 틀리면 제작을 멈춘다.
    """
    from shapely import affinity
    from mytown_pipeline.buildings import FACADE_STYLES, WALL_BLANK
    path = tmp_path / FORMS_FILE
    path.parent.mkdir()
    doc = {"kind": "building-forms", "source": "v", "observedAt": "2026-12-11", "basis": "estimated",
           "items": [{"id": "S", "roof": "flat", "windows": ["north", "east"], "windowStyle": "shop", "storefront": True},
                     {"id": "K", "roof": "flat", "windows": ["northeast"]},
                     {"id": "X", "roof": "flat", "windows": ["south"]}]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    fs = load_forms(tmp_path)
    assert fs.forms["S"].appearance == Appearance(faces=("north", "east"), style="shop", storefront=True)
    assert fs.forms["S"].appearance.value() == {}, "형식 값은 바꾸지 않는다 (note 에만 남김)"

    out = _read([Feature(shapely.box(0, 0, 20, 12), {"bd_mgt_sn": "S", "gro_flo_co": "3", "bdtyp_cd_nm": "공동주택"}),
                 Feature(affinity.rotate(shapely.box(100, 0, 116, 12), 45, origin=(100, 0)),
                         {"bd_mgt_sn": "K", "gro_flo_co": "2", "bdtyp_cd_nm": "교육연구시설"}),
                 Feature(shapely.box(200, 0, 210, 10), {"bd_mgt_sn": "X"})])
    s, k, x = out["S"], out["K"], out["X"]
    assert s.facade.style == "house" and not s.facade.storefront, "관찰 전: 주용도 기준 추정"
    rep = apply_forms([s, k, x], fs)
    assert rep["appearance"]["faces"] == 2 and rep["appearance"]["windows"] == 2
    assert rep["appearance"]["facesWithoutFacade"] == ["X"], "층수 근거가 없는 건물은 그릴 창이 없다"
    assert x.facade is None

    # S: 북·동 면만 창, 양식 shop·1층 상점 유리면, 창 간격은 shop 목표 간격
    assert s.facade.observed and s.facade.style == "shop" and s.facade.storefront and s.facade.bay == 3.0
    normal, _, kind, style, extra = _wall_kinds(s)
    seen = (normal[:, 1] > 0.9) | (normal[:, 0] > 0.9)
    assert (kind[seen] == WALL_WINDOWS).all() and (kind[~seen] == WALL_BLANK).all()
    assert (style[seen] == FACADE_STYLES.index("shop") + 1).all() and (extra[seen] == 1).all()
    fv = s.info["facade"]
    assert fv["basis"] == "estimated" and fv["value"]["style"] == "shop" and fv["value"]["storefront"] is True
    assert fv["value"]["bayM"] == 3.0 and "창이 보이는 면(북·동)" in fv["note"] and "ADR-0028" in fv["note"]
    assert "창 면" in s.info["form"]["note"] and "windows" not in s.info["form"]["value"]

    # K: 45° 기운 건물은 북동쪽 면 하나만. 양식은 주용도 기준 그대로
    assert k.facade.style == "generic"
    normal, _, kind, _, _ = _wall_kinds(k)
    ne = normal @ np.array([1.0, 1.0]) > 1.4
    assert ne.sum() == 1 and (kind[ne] == WALL_WINDOWS).all() and (kind[~ne] == WALL_BLANK).all()

    for bad, msg in (({"windows": []}, "windows"), ({"windows": ["up"]}, "windows"), ({"windows": ["north", "north"]}, "두 번"),
                     ({"windows": ["north"], "rear": "south"}, "함께"), ({"windowStyle": "shop"}, "함께"),
                     ({"windows": ["north"], "windowStyle": "glass"}, "windowStyle"),
                     ({"windows": ["north"], "storefront": "yes"}, "storefront")):
        path.write_text(json.dumps({**doc, "items": [{"id": "S", "roof": "flat", **bad}]}), encoding="utf-8")
        with pytest.raises(ValueError, match=msg):
            load_forms(tmp_path)


def test_voids_cut_open_courtyard(tmp_path):
    """뚫린 마당 (ADR-0023 7장): 경기장처럼 관람석 바깥선까지 한 덩이인 도형에서 지붕 없는 마당을 뺀다."""
    path = tmp_path / FORMS_FILE
    path.parent.mkdir()
    void = [[1010.0, 2010.0], [1050.0, 2010.0], [1050.0, 2030.0], [1010.0, 2030.0]]
    doc = {"kind": "building-forms", "source": "v", "observedAt": "2026-12-10", "basis": "estimated",
           "items": [{"id": "S", "roof": "flat", "voids": [void]}]}
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="crs"):
        load_forms(tmp_path)
    path.write_text(json.dumps({**doc, "crs": "EPSG:5179"}), encoding="utf-8")
    fs = load_forms(tmp_path)
    assert fs.forms["S"].voids == (tuple(map(tuple, void)),)
    bad = {**doc, "crs": "EPSG:5179", "items": [{"id": "S", "roof": "flat", "voids": [[[0, 0], [1, 1]]]}]}
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="뚫린 마당"):
        load_forms(tmp_path)

    out = _read([Feature(shapely.box(0, 0, 60, 40), {"bd_mgt_sn": "S", "gro_flo_co": "3"}),
                 Feature(shapely.box(100, 0, 120, 10), {"bd_mgt_sn": "T", "gro_flo_co": "1"})])
    s, t = out["S"], out["T"]
    origin = (1000.0, 2000.0)
    far = RoofForm("flat", voids=(((1100.0, 2100.0), (1110.0, 2100.0), (1110.0, 2110.0)),))
    rep = apply_forms([s, t], _forms(S=fs.forms["S"], T=far), origin)
    assert s.footprint.area == pytest.approx(60 * 40 - 40 * 20) and len(s.footprint.interiors) == 1
    assert rep["voids"] == {"applied": 1, "areaM2": 800.0, "skipped": [{"id": "T", "reason": "건물 도형 밖으로 나감"}]}
    assert "뚫린 마당 1곳(800 m²)" in s.info["form"]["note"] and t.footprint.area == 200
    prim = buildings_primitive([s], 0, facade=False)
    up = prim.indices.reshape(-1, 3)[prim.normals[prim.indices.reshape(-1, 3)[:, 0], 2] > 0.9]
    roof_area = sum(abs(float(np.cross(prim.positions[c][:2] - prim.positions[a][:2],
                                       prim.positions[d][:2] - prim.positions[a][:2]))) / 2 for a, c, d in up)
    assert roof_area == pytest.approx(1600.0, rel=1e-6), "지붕은 마당을 뺀 고리에만"
    with pytest.raises(ValueError, match="원점"):
        apply_forms([out["S"]], _forms(S=fs.forms["S"]))
