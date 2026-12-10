"""건물 1층 현관 보정 (ADR-0023)."""

from __future__ import annotations

import json

import numpy as np
import pytest
import shapely
from shapely.geometry.polygon import orient

from mytown_pipeline.buildings import Building, buildings_primitive
from mytown_pipeline.entrances import (DOOR_HEIGHT_M, ENTRANCES_FILE, SINK_M, WALL_ENTRANCE, EntranceObs, EntranceSet,
                                       apply_entrances, load_entrances, vestibule_of, vestibule_walls)

flat = lambda x, y: np.full(np.shape(x), 10.0)  # noqa: E731 — 지면 높이 10 m


def _building(key="B1", box=(0, 0, 20, 10)):
    from mytown_pipeline.buildings import Facade
    fac = Facade(style="apartment", floors=5, floor_h=2.8, bay=3.0, storefront=False, ground_z=10.0)
    return Building(key=key, footprint=orient(shapely.box(*box), sign=1.0),
                    info={"id": key, "entrances": {"value": None, "basis": "missing"}},
                    base_z=9.7, top_z=24.0, color=(200, 200, 200), facade=fac)


def _sq(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _set(**items) -> EntranceSet:
    return EntranceSet(source="test-viewer", observed_at="2026-12-10", roof_color=(134, 115, 106),
                       items={k: tuple(v) for k, v in items.items()}, file_hash="0")


def test_vestibule_closes_gap_and_puts_door_on_outer_face():
    """북쪽 벽에서 0.4 m 떨어진 4 × 4 m 사각형: 틈을 메워 벽에 붙이고, 문은 바깥(북쪽) 면 가운데."""
    b = _building()
    v, why = vestibule_of(EntranceObs("E1", _sq(8, 10.4, 12, 14.4), top=3.5), b.footprint, (0.0, 0.0), flat)
    assert why is None
    minx, miny, maxx, maxy = v.polygon.bounds
    assert (minx, miny, maxx, maxy) == pytest.approx((8, 10, 12, 14.4)), "벽(y=10)까지 메우고 건물 안은 뺌"
    assert v.door == (10.0, 14.4, 10.0), "문 가운데 = 바깥 면 가운데, z = 문 앞 지면"
    assert v.top_z == pytest.approx(13.5) and v.base_z == pytest.approx(10.0 - SINK_M)
    pts = np.asarray(v.polygon.exterior.coords)
    a, c = pts[v.door_edge], pts[v.door_edge + 1]
    assert a[1] == pytest.approx(14.4) and c[1] == pytest.approx(14.4)


def test_vestibule_in_recess_and_far_square():
    """건물 도형에 겹친 사각형은 벽 밖만, 벽에서 멀리 떨어진 사각형은 현관 상자로 보지 않는다."""
    b = _building()
    v, why = vestibule_of(EntranceObs("E3", _sq(8, 8, 12, 12.5), top=3.6), b.footprint, (0.0, 0.0), flat)
    assert why is None and v.polygon.bounds == pytest.approx((8, 10, 12, 12.5))
    v, why = vestibule_of(EntranceObs("E4", _sq(8, 14, 12, 18), top=2.9), b.footprint, (0.0, 0.0), flat)
    assert v is None and "떨어짐" in why


def test_vestibule_in_front_of_core_recess_faces_out():
    """계단실 홈(북쪽 벽이 x 9~11 에서 1.5 m 들어감) 바로 앞 상자: 홈 모서리가 가장 가깝지만 문은 홈 옆이 아니라
    본 벽 바깥(북쪽)을 향한다."""
    # 홈 옆벽이 첫 변이 되도록 꼭짓점 순서를 잡고, 본 벽 동쪽은 한 직선 위에서 두 변(11→12.5, 12.5→20)으로 나눔
    fp = orient(shapely.Polygon([(11, 10), (11, 8.5), (9, 8.5), (9, 10), (0, 10), (0, 0), (20, 0), (20, 10),
                                 (12.5, 10.02)]), sign=1.0)
    v, why = vestibule_of(EntranceObs("E7", _sq(8.5, 10, 11.5, 12.6), top=4.4), fp, (0.0, 0.0), flat)
    assert why is None
    assert v.door == (10.0, 12.6, 10.0), "문은 바깥(북쪽) 면 가운데"


def test_origin_shift():
    """보정 자료는 EPSG:5179, 건물은 지역 좌표: 원점을 빼서 맞춘다."""
    b = _building()
    v, why = vestibule_of(EntranceObs("E1", _sq(1008, 2010, 1012, 2014), top=3.5), b.footprint, (1000.0, 2000.0), flat)
    assert why is None and v.door == (10.0, 14.0, 10.0)


def test_apply_fills_entrances_and_reports():
    b = _building()
    rep = apply_entrances([b], _set(B1=[EntranceObs("E1", _sq(8, 10.4, 12, 14.4), 3.5),
                                        EntranceObs("E9", _sq(8, 20, 12, 24), 3.5)],
                                    B2=[EntranceObs("E2", _sq(0, 0, 2, 2), 3.5)]), (0.0, 0.0), flat)
    assert rep["drawn"] == 1 and rep["notInRegion"] == ["B2"]
    assert [s["id"] for s in rep["skipped"]] == ["E9"]
    e = b.info["entrances"]
    assert e["basis"] == "estimated" and e["source"] == "test-viewer" and e["value"] == [[10.0, 14.4, 10.0]]
    assert len(b.entrances) == 1
    assert apply_entrances([b], None, (0.0, 0.0), flat) == {"available": False}


def test_mesh_has_vestibule_only_with_facade():
    """근경(창 속성 있음): 상자 벽 3면(건물에 붙은 면 제외) + 지붕, 문 면만 넷째 값 1. 원경: 상자 없음."""
    b = _building()
    apply_entrances([b], _set(B1=[EntranceObs("E1", _sq(8, 10.4, 12, 14.4), 3.5)]), (0.0, 0.0), flat)
    plain = buildings_primitive([_building()], material=0)
    near = buildings_primitive([b], material=0)
    code = near.attributes["_FACADE"]
    ent = code[:, 2] == WALL_ENTRANCE
    assert ent.sum() == 3 * 4, "바깥·양옆 세 면"
    assert (code[ent, 3] == 1).sum() == 4, "문 면 하나"
    assert np.all(code[ent, 1] == 35), "상자 높이 3.5 m × 10"
    wall = near.attributes["_WALL"][ent & (code[:, 3] == 1)]
    assert wall[:, 0].min() == pytest.approx(-2.0) and wall[:, 0].max() == pytest.approx(2.0), "면 가운데 기준 m"
    assert wall[:, 1].max() == pytest.approx(3.5) and wall[:, 1].min() == pytest.approx(-SINK_M)
    # 계단실 기둥 자리에서 북쪽 벽이 셋으로 나뉨 + 상자 벽 + 지붕 사각형
    assert len(near.positions) == len(plain.positions) + 2 * 4 + 3 * 4 + 4
    assert np.all(near.feature_ids == 0), "상자를 누르면 같은 건물"
    roof = near.positions[-4:]
    assert np.allclose(roof[:, 2], 13.5) and tuple(near.colors[-1][:3]) == (134, 115, 106), "관찰한 상자 지붕 색"
    far = buildings_primitive([b], material=0, facade=False)
    assert len(far.positions) == len(plain.positions)
    walls = vestibule_walls(b.entrances[0], 1)
    assert walls[0][:, 2].max() - 10.0 >= DOOR_HEIGHT_M


def _write(tmp_path, doc):
    p = tmp_path / ENTRANCES_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _doc(**over):
    doc = {"kind": "building-entrances", "source": "v", "observedAt": "2026-12-10", "basis": "estimated",
           "crs": "EPSG:5179", "colors": {"roof": "#86736a"},
           "items": [{"building": "B1", "entrances": [{"id": "E1", "polygon": [list(p) for p in _sq(0, 0, 4, 4)],
                                                        "topM": 3.5}]}]}
    doc.update(over)
    return doc


def test_load_and_reject(tmp_path):
    assert load_entrances(tmp_path) is None
    _write(tmp_path, _doc())
    s = load_entrances(tmp_path)
    assert s.roof_color == (134, 115, 106) and s.items["B1"][0].top == 3.5
    assert s.report() == {"file": ENTRANCES_FILE, "source": "v", "observedAt": "2026-12-10", "buildings": 1,
                          "entrances": 1}
    bad = [
        _doc(kind="x"), _doc(basis="source"), _doc(crs="EPSG:4326"), _doc(colors={"roof": "brown"}),
        _doc(items=[{"building": "B1", "entrances": [{"id": "E1", "polygon": [[0, 0], [4, 0], [4, 4], [0, 4]],
                                                       "topM": 9.0}]}]),
        _doc(items=[{"building": "B1", "entrances": [{"id": "E1", "polygon": [[0, 0], [4, 4], [4, 0], [0, 4]],
                                                       "topM": 3.5}]}]),
        _doc(items=[{"building": "B1", "entrances": []}]),
        _doc(items=[{"building": "B1", "entrances": [{"id": "E1", "polygon": [[0, 0], [4, 0], [4, 4]], "topM": 3.5},
                                                      {"id": "E1", "polygon": [[0, 0], [4, 0], [4, 4]], "topM": 3.5}]}]),
    ]
    for doc in bad:
        _write(tmp_path, doc)
        with pytest.raises(ValueError):
            load_entrances(tmp_path)


def test_core_strip_above_entrance():
    """현관 위 계단실 기둥(ADR-0023): 상자가 붙은 북쪽 벽의 상자 폭(4 m) 구간이 벽 종류 5, 가로 좌표는 가운데 0 기준 m.
    복도식(through)이면 건물을 지나 남쪽 벽에도."""
    from dataclasses import replace
    from mytown_pipeline.buildings import WALL_CORE, core_segments
    b = _building()
    apply_entrances([b], _set(B1=[EntranceObs("E1", _sq(8, 10.4, 12, 14.4), 3.5)]), (0.0, 0.0), flat)
    segs = core_segments(b.footprint, b.entrances, through=False)
    assert len(segs) == 1 and segs[0].bounds == pytest.approx((8, 10, 12, 10))
    code = buildings_primitive([b], material=0).attributes["_FACADE"]
    pos = buildings_primitive([b], material=0).positions
    core = code[:, 2] == WALL_CORE
    assert core.sum() == 4 and np.allclose(pos[core][:, 1], 10.0) and set(np.round(pos[core][:, 0], 6)) == {8.0, 12.0}
    wall = buildings_primitive([b], material=0).attributes["_WALL"][core]
    assert sorted(set(np.round(wall[:, 0], 6))) == [-2.0, 2.0] and np.all(code[core, 3] == 0)
    two = core_segments(b.footprint, b.entrances, through=True)
    assert len(two) == 2 and two[1].bounds == pytest.approx((8, 0, 12, 0))
    b.facade = replace(b.facade, corridor=(0.0, -1.0))
    code = buildings_primitive([b], material=0).attributes["_FACADE"]
    assert (code[:, 2] == WALL_CORE).sum() == 8, "복도식: 남쪽 복도 벽에도"
