"""건물 벽 글자 보정 (ADR-0023)."""

from __future__ import annotations

import json

import numpy as np
import pytest
import shapely
from shapely.geometry.polygon import orient

from mytown_pipeline.buildings import Building, Facade, buildings_primitive
from mytown_pipeline.wallsigns import (FIT_TOL_M, OFFSET_M, SHIFT_MAX_M, SIGNS_FILE, SignObs, SignSet, apply_signs, load_signs,
                                       place_signs, signs_primitive)

flat = lambda x, y: np.full(np.shape(x), 10.0)  # noqa: E731 — 지면 높이 10 m


def _building(key="B1", box=(0, 0, 30, 10), label=1101):
    fac = Facade(style="apartment", floors=10, floor_h=2.8, bay=3.0, storefront=False, ground_z=10.0,
                 slab_axis=(1.0, 0.0), label=label)
    return Building(key=key, footprint=orient(shapely.box(*box), sign=1.0),
                    info={"id": key, "facade": {"value": {"sideLabel": label}, "basis": "estimated"}},
                    base_z=9.7, top_z=38.0, color=(200, 200, 200), facade=fac)


def _obs(text, at, z=20.0, h=1.5, w=5.0, font="sans"):
    return SignObs(text=text, at=at, z=z, height=h, width=w, color="#3c3c3c", font=font, wall="서쪽 끝 벽")


def _set(**items) -> SignSet:
    return SignSet(source="test-viewer", observed_at="2026-12-10", items={k: tuple(v) for k, v in items.items()},
                   file_hash="0")


def test_sign_stands_on_nearest_wall_reading_left_to_right():
    """서쪽 끝 벽(x=0, 길이 10 m) 가운데에서 0.3 m 밖을 짚은 글자: 벽 앞 OFFSET_M 에 서고, 밖(서쪽)에서 동쪽을 보면 왼쪽(북)→오른쪽(남)."""
    b = _building()
    [(obs, ws, why, d)] = place_signs([_obs("펜테리움", (-0.3, 5.0))], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert why is None and d == 0.0
    c = np.asarray(ws.corners)
    assert np.allclose(c[:, 0], -OFFSET_M) and ws.normal == (-1.0, 0.0, 0.0)
    assert c[0, 1] == pytest.approx(7.5) and c[1, 1] == pytest.approx(2.5), "동쪽을 보는 사람의 오른쪽 = 남쪽"
    assert c[0, 2] == pytest.approx(10.0 + 20.0 - 0.75) and c[2, 2] == pytest.approx(10.0 + 20.0 + 0.75)


def test_signs_on_short_wall_move_together():
    """벽(10 m) 끝 쪽을 짚어 6 m 글자가 1 m 나가면, 같은 벽의 작은 글자도 함께 옮겨 가운데 맞춤을 지킨다.
    한도(SHIFT_MAX_M)보다 많이 나가면 뺀다."""
    b = _building()
    big, small = _obs("펜테리움", (-0.2, 8.0), w=6.0), _obs("1101", (-0.2, 8.0), z=17.0, w=2.5, font="serif")
    out = place_signs([big, small], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert [d for *_, d in out] == [pytest.approx(1.0 - FIT_TOL_M)] * 2, "벽 끝 여유(FIT_TOL_M)만큼 덜 옮김"
    mids = [np.asarray(ws.corners)[:2, 1].mean() for _, ws, _, _ in out]
    assert mids == [pytest.approx(7.0 + FIT_TOL_M)] * 2
    far = place_signs([_obs("펜테리움", (-0.2, 9.9), w=6.0)], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert far[0][1] is None and "넘게 나감" in far[0][2]
    assert 9.9 + 3.0 - 10.0 > SHIFT_MAX_M
    gone = place_signs([_obs("금강", (-3.0, 5.0))], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert gone[0][1] is None and "떨어짐" in gone[0][2]
    high = place_signs([_obs("금강", (-0.2, 5.0), z=28.5)], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert high[0][1] is None and "위로" in high[0][2]


def test_wall_split_on_one_line_counts_as_one_wall():
    """원자료 도형에서 서쪽 끝 벽(12 m)이 한 직선 위의 두 변(6 m + 6 m, 가운데 꼭짓점이 1 cm 비낌)으로 나뉘어도, 꼭짓점 위를
    짚은 8 m 글자는 옮기지 않고 그대로 선다 (206동 서쪽 끝 벽)."""
    fp = orient(shapely.Polygon([(0, 0), (30, 0), (30, 12), (0, 12), (0.01, 6)]), sign=1.0)
    b = Building(key="B1", footprint=fp, info={"id": "B1"}, base_z=9.7, top_z=38.0, color=(200, 200, 200), facade=None)
    [(obs, ws, why, d)] = place_signs([_obs("무지개마을", (-0.2, 6.0), w=8.0)], b.footprint, (0.0, 0.0), flat, b.top_z)
    assert why is None and d == 0.0
    c = np.asarray(ws.corners)
    assert sorted(c[:2, 1]) == [pytest.approx(2.0, abs=0.01), pytest.approx(10.0, abs=0.01)]


def test_apply_replaces_auto_label_and_mesh_uv_rows():
    """글자가 선 건물은 자동 동 번호를 쓰지 않고(_LABEL 없음), 글자 사각형 UV 는 글자 목록 줄 i/n ~ (i+1)/n."""
    b, other = _building(), _building("B2", (100, 0, 130, 10), label=1102)
    rep = apply_signs([b, other], _set(B1=[_obs("펜테리움", (-0.2, 5.0)), _obs("1101", (-0.2, 5.0), z=17.0, w=2.5)],
                                       B9=[_obs("x", (0, 0))]), (0.0, 0.0), flat)
    assert rep["drawn"] == 2 and rep["notInRegion"] == ["B9"] and rep["autoLabelsReplaced"] == 1
    assert b.facade.label == 0 and "sideLabel" not in b.info["facade"]["value"]
    assert b.info["wallSigns"]["value"] == ["펜테리움", "1101"] and b.info["wallSigns"]["basis"] == "estimated"
    assert other.facade.label == 1102 and "wallSigns" not in other.info
    prim = buildings_primitive([b], material=0)
    assert "_LABEL" not in (prim.attributes or {})
    sp, meta = signs_primitive([b, other], material=6)
    assert meta == [{"text": "펜테리움", "color": "#3c3c3c", "font": "sans"},
                    {"text": "1101", "color": "#3c3c3c", "font": "sans"}]
    assert sp.positions.shape == (8, 3) and sp.indices.tolist()[:6] == [0, 1, 2, 0, 2, 3]
    assert sp.uvs[:4].tolist() == [[0, 0.5], [1, 0.5], [1, 0], [0, 0]]
    assert sp.uvs[4:].tolist() == [[0, 1], [1, 1], [1, 0.5], [0, 0.5]]
    assert signs_primitive([other], material=6) is None
    assert apply_signs([b], None, (0.0, 0.0), flat) == {"available": False}


def _write(tmp_path, items, **head):
    p = tmp_path / SIGNS_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"kind": "wall-signs", "source": "v", "observedAt": "2026-12-10", "basis": "estimated",
                             "crs": "EPSG:5179", **head, "items": items}, ensure_ascii=False), encoding="utf-8")


def test_loader_reads_and_rejects(tmp_path):
    ok = {"text": "펜테리움", "at": [1.0, 2.0], "zM": 20.0, "heightM": 1.6, "widthM": 6.5, "color": "#3c3c3c",
          "font": "sans"}
    _write(tmp_path, [{"building": "B1", "signs": [ok]}])
    s = load_signs(tmp_path)
    assert s.report()["signs"] == 1 and s.items["B1"][0].text == "펜테리움"
    assert load_signs(tmp_path / "none") is None
    for bad, msg in [({**ok, "text": " 금강"}, "빈칸"), ({**ok, "font": "cursive"}, "font"),
                     ({**ok, "color": "#3C3C3C"}, "소문자"), ({**ok, "heightM": 20}, "밖"),
                     ({**ok, "zM": 0.5}, "지면 아래"), ({**ok, "at": [1.0]}, "at")]:
        _write(tmp_path, [{"building": "B1", "signs": [bad]}])
        with pytest.raises(ValueError, match=msg):
            load_signs(tmp_path)
    _write(tmp_path, [{"building": "B1", "signs": [ok]}], basis="source")
    with pytest.raises(ValueError, match="estimated"):
        load_signs(tmp_path)
    _write(tmp_path, [{"building": "B1", "signs": [ok]}, {"building": "B1", "signs": [ok]}])
    with pytest.raises(ValueError, match="두 번"):
        load_signs(tmp_path)
