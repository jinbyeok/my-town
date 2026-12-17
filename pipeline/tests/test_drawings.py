"""도면 기반 건물 형태와 시험 지도 (ADR-0031)."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import Polygon, box

from mytown_pipeline.buildings import Building, buildings_primitive
from mytown_pipeline.cli import main
from mytown_pipeline.crs import lonlat_to_5179, xy5179_to_lonlat
from mytown_pipeline.drawings import (DRAWINGS_DIR, OLD_DRAWINGS_FILE, Frame, _by_angle, _curve, _inset, apply_drawings, load_drawings)

from .conftest import REPO, X0, Y0
from .test_build import _build, _glb_arrays, _tiles

TRIAL = REPO / "regions" / "_trials" / "lotte-jamsil"
ANCHOR = [round(v, 7) for v in xy5179_to_lonlat(X0 + 100, Y0 + 100)]
ORIGIN = tuple(float(v) for v in lonlat_to_5179(*ANCHOR))  # 기준점이 지역 좌표 (0, 0)


def _sq(w, h=None, cx=0.0, cy=0.0):
    """화소 사각형 (1 화소 = 1 m, 기준점 (0, 0), y 는 아래로)."""
    h = h or w
    return [[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]]


def _est(v):
    return {"value": v, "basis": "estimated"}


def _doc(parts, outlines=None, height=40.0, **kw):
    return {"kind": "drawing-buildings", "basis": "estimated", "source": "seoul-eims-2009-9", "observedAt": "2026-12-16",
            "documents": [{"id": "plan", "title": "시험 문서", "file": "a.pdf", "figure": "그림 1", "reads": "윤곽"}],
            "frame": {"anchorPx": [0, 0], "anchorLonLat": ANCHOR, "rotationDeg": 0, "mPerPx": 1.0},
            "outlines": outlines or {"a": {"px": _sq(20)}},
            "buildings": [{"id": "d1", "evidence": ["plan"], "info": {"name": _est("시험동"), "heightM": _est(height)},
                           "parts": parts, **kw}]}


def _write(region_dir: Path, doc, site="s1") -> Path:
    path = region_dir / DRAWINGS_DIR / f"{site}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return region_dir


def _flat(x, y):
    return np.zeros(np.shape(x))


def _apply(tmp_path, doc, existing=(), ground=_flat):
    buildings = list(existing)
    report = apply_drawings(buildings, load_drawings(_write(tmp_path, doc)), ORIGIN, ground)
    return {b.key: b for b in buildings}, report


def _faces(b: Building):
    """건물 하나의 모든 삼각형 (N, 3, 3)과 정점 법선 (N, 3)."""
    tri, nor = [], []
    for (v, n, t, *_), _ in b.solid:
        tri.append(v[t.reshape(-1, 3)])
        nor.append(n[t.reshape(-1, 3)[:, 0]])
    return np.vstack(tri), np.vstack(nor)


def _volume(b: Building) -> float:
    """닫힌 입체의 부피 (밑면은 만들지 않으므로 z = 0 에 놓인 부품만 맞다)."""
    t, _ = _faces(b)
    return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6)


def _widths(b: Building, z: float) -> tuple[float, float]:
    v = np.vstack([m[0] for m, _ in b.solid])
    at = v[np.abs(v[:, 2] - z) < 1e-6]
    return float(np.ptp(at[:, 0])), float(np.ptp(at[:, 1]))


PRISM = [{"id": "p", "outline": "a", "z": [0, 40], "color": "#808080"}]


def test_no_file_changes_nothing(tmp_path: Path):
    assert load_drawings(tmp_path) == []
    buildings = [object()]
    assert apply_drawings(buildings, [], ORIGIN, _flat) == {"available": False}
    assert len(buildings) == 1


def test_frame_places_pixels_on_the_map():
    """화소 → 지도: 축척, y 뒤집기, 정동에서 반시계 회전. 5179 격자 북쪽과 정북의 차이도 맞춘다."""
    f = Frame((10, 10), (127.10264, 37.512553), 90.0, 0.5)
    assert np.allclose(f.enu(np.array([[10, 10], [30, 10], [10, 0]])), [[0, 0], [0, 10], [-5, 0]], atol=1e-9)
    g = Frame((0, 0), (127.10264, 37.512553), 23.8, 0.16535)
    px = np.array([[0.0, 0.0], [1500.0, -900.0]])
    lon, lat = xy5179_to_lonlat(*g.to_5179(px).T)
    from pyproj import Geod
    az, _, dist = Geod(ellps="GRS80").inv(lon[0], lat[0], lon[1], lat[1])
    east, north = g.enu(px)[1]
    assert dist == pytest.approx(np.hypot(east, north), abs=0.02)
    assert az == pytest.approx(np.degrees(np.arctan2(east, north)), abs=0.01)


def test_prism_and_taper_geometry(tmp_path: Path):
    b = _apply(tmp_path, _doc(PRISM))[0]["d1"]
    assert b.top_z == 40.0 and b.footprint.area == pytest.approx(400, rel=1e-3)
    # 바닥은 최저 지면보다 0.3 m 아래까지 내려간다. 부피는 z = 0 위만 (밑면 없음)
    assert min(m[0][:, 2].min() for m, _ in b.solid) == pytest.approx(-0.3)
    taper = [{"id": "p", "sections": [{"z": 0, "outline": "a"}, {"z": 40, "outline": "a", "scale": 0.5}], "color": "#808080"}]
    t = _apply(tmp_path, _doc(taper))[0]["d1"]
    assert _widths(t, 40)[0] == pytest.approx(10, rel=5e-3)  # 격자 북쪽과 정북의 차이(약 0.2°)만큼 돌아 있다
    for x in (b, t):
        tri, nor = _faces(x)
        geo = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        assert np.all(np.einsum("ij,ij->i", geo, nor) > 0)  # 감긴 방향과 법선이 같다
        assert np.allclose(np.linalg.norm(nor, axis=1), 1)
        walls = np.abs(nor[:, 2]) < 0.9
        mid = tri.mean(axis=1)
        assert np.all(np.einsum("ij,ij->i", nor[walls][:, :2], mid[walls][:, :2]) > 0)  # 벽은 바깥을 본다


def test_bands_windows_and_inset(tmp_path: Path):
    win = {"style": "office", "rows": 3, "floorHeightM": 4, "bayM": 2, "withinPx": [-11, -11, 11, -8]}
    parts = [{"id": "p", "sections": [{"z": 0, "outline": "a", "insetM": 1}, {"z": 40, "outline": "a", "insetM": -1}],
              "bands": [{"toZ": 12, "color": "#102030", "windows": win}, {"toZ": 40, "color": "#405060"}]}]
    b = _apply(tmp_path, _doc(parts))[0]["d1"]
    assert _widths(b, 40)[0] == pytest.approx(22, rel=5e-3)
    assert _widths(b, 12)[0] == pytest.approx(18 + 4 * 12 / 40, rel=5e-3)  # 단면 사이는 곧게
    prim = buildings_primitive([b], 1)
    code, wall = prim.attributes["_FACADE"], prim.attributes["_WALL"]
    on = code[:, 2] == 1
    assert on.sum() == 4  # 창은 화소 상자 안의 북쪽 변 하나만 (화소 y 가 작은 쪽이 북)
    assert np.all(prim.normals[on][:, 1] > 0.9) and np.all(code[on][:, 0] == 4) and np.all(code[on][:, 1] == 3)
    assert wall[on][:, 0].max() == 9 and wall[on][:, 1].max() == pytest.approx(3)  # 폭 18 m ÷ 2 m, 12 m ÷ 4 m
    assert {tuple(c) for c in prim.colors[:, :3].tolist()} >= {(0x10, 0x20, 0x30), (0x40, 0x50, 0x60)}
    assert buildings_primitive([b], 1, facade=False).attributes is None


def test_parapet_lowers_the_roof_floor(tmp_path: Path):
    parts = [{**PRISM[0], "roof": {"color": "#111111", "parapetM": 1.0, "floorZ": 36}}]
    b = _apply(tmp_path, _doc(parts))[0]["d1"]
    tri, nor = _faces(b)
    up = nor[:, 2] > 0.9
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    z = tri[:, :, 2].mean(axis=1)
    assert area[up & (np.abs(z - 36) < 1e-6)].sum() == pytest.approx(18 * 18, rel=1e-3)
    assert area[up & (np.abs(z - 40) < 1e-6)].sum() == pytest.approx(400 - 18 * 18, rel=1e-3)
    for bad in ({"parapetM": 1.0}, {"floorZ": 36}):
        with pytest.raises(ValueError, match="난간"):
            load_drawings(_write(tmp_path, _doc([{**PRISM[0], "roof": bad}])))


def test_seam_groove_and_split_top(tmp_path: Path):
    seam = {"linePx": [[-10, 0], [10, 0]], "widthM": [[0, 4], [40, 4]], "depthM": 1.0, "splitZ": 30, "color": "#222222"}
    parts = [{"id": "p", "sections": [{"z": z, "outline": "a"} for z in (0, 30, 40)], "color": "#808080", "seam": seam}]
    b = _apply(tmp_path, _doc(parts))[0]["d1"]
    tri, nor = _faces(b)
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    z = tri[:, :, 2].mean(axis=1)
    up = nor[:, 2] > 0.9
    assert area[up & (np.abs(z - 30) < 1e-6)].sum() == pytest.approx(400 - 2 * 4, rel=2e-2)  # 홈 둘을 뺀 지붕
    assert area[up & (np.abs(z - 40) < 1e-6)].sum() == pytest.approx(400 - 20 * 4, rel=2e-2)  # 갈라진 두 조각
    top = np.vstack([m[0] for m, _ in b.solid])
    assert not np.any((top[:, 2] > 30 + 1e-6) & (np.abs(top[:, 1]) < 1.9))  # 갈라진 사이는 비어 있다


def test_rings(tmp_path: Path):
    sq = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float)
    assert Polygon(_inset(sq, 1)).area == pytest.approx(64)
    corner = np.array([True, True, True, True])
    c = _curve(sq, np.array([4, 4, 4, 4]), corner)
    assert len(c) == 16 and Polygon(c).area == pytest.approx(100)  # 모서리끼리는 곧은 변
    th = np.arange(12) * 2 * np.pi / 12
    ring = np.column_stack([np.cos(th), np.sin(th)]) * 10
    smooth = _curve(ring, np.full(12, 8), np.zeros(12, dtype=bool))
    assert np.abs(np.hypot(*smooth.T) - 10).max() < 0.05  # 원 위의 점은 원으로 이어진다
    assert Polygon(_by_angle(smooth, 64, "o")).area == pytest.approx(Polygon(smooth).area, rel=0.01)
    with pytest.raises(ValueError, match="보이지 않는"):
        _by_angle(np.array([[0, 0], [10, 0], [10, 10], [9, 10], [9, 1], [0, 1]], dtype=float), 32, "ㄴ자")


def test_replaces_and_reports_overlaps(tmp_path: Path):
    def old(key, poly):
        return Building(key=key, footprint=poly, info={"id": key}, base_z=0, top_z=3, color=(1, 2, 3))
    existing = [old("A", box(-5, -5, 5, 5)), old("B", box(8, 8, 12, 12)), old("C", box(50, 50, 60, 60))]
    got, rep = _apply(tmp_path, _doc(PRISM, replaces=["A", "Z"]), existing)
    assert sorted(got) == ["B", "C", "d1"]
    assert rep["replaced"] == ["A"] and rep["replaceNotFound"] == ["Z"]
    assert rep["overlapNotReplaced"] == [{"id": "B", "share": 0.25}]
    assert got["d1"].info["heightM"]["basis"] == "estimated" and got["d1"].info["use"]["basis"] == "missing"
    # 비탈: 한 단지의 건물은 1층 바닥 높이 하나(윤곽 지면 높이의 중앙값)를 함께 쓰고 바닥은 최저 지면 아래까지 내린다
    slope, _ = _apply(tmp_path, _doc(PRISM), ground=lambda x, y: np.asarray(x) * 0.1 + 50)
    assert slope["d1"].top_z == pytest.approx(90, abs=0.01)
    assert slope["d1"].base_z == pytest.approx(49 - 0.3, abs=0.01)
    assert min(m[0][:, 2].min() for m, _ in slope["d1"].solid) == pytest.approx(slope["d1"].base_z)


def test_rejects_bad_files(tmp_path: Path):
    good = _doc(PRISM)
    load_drawings(_write(tmp_path, good))
    cases = [
        (lambda d: d.update(basis="source"), "estimated"),
        (lambda d: d["buildings"][0].update(evidence=[]), "근거"),
        (lambda d: d["buildings"][0].update(evidence=["nope"]), "근거"),
        (lambda d: d["documents"][0].pop("figure"), "figure"),
        (lambda d: d["buildings"][0]["info"]["heightM"].update(value=50), "높이"),
        (lambda d: d["buildings"][0]["info"]["name"].pop("basis"), "basis"),
        (lambda d: d["buildings"][0]["parts"][0].update(outline="b"), "outlines"),
        (lambda d: d["buildings"][0]["parts"][0].update(z=[40, 0]), "단면"),
        (lambda d: d["buildings"][0]["parts"][0].update(bands=[{"toZ": 30, "color": "#000000"}]), "띠"),
        (lambda d: d["outlines"]["a"].update(px=[[0, 0], [10, 10], [10, 0], [0, 10]]), "다각형"),
        (lambda d: d["buildings"].append(copy.deepcopy(d["buildings"][0])), "두 번"),
    ]
    for change, msg in cases:
        doc = copy.deepcopy(good)
        change(doc)
        with pytest.raises(ValueError, match=msg):
            load_drawings(_write(tmp_path, doc))
    floating = _doc([{**PRISM[0], "z": [5, 40]}])
    with pytest.raises(ValueError, match="땅에 닿는"):
        _apply(tmp_path, floating)


def _second(dx=200.0, bid="d2", outline=20, **kw):
    """다른 배치도(축척 0.5 m/화소, 90° 회전)를 쓰는 둘째 단지. 기준점은 첫 단지에서 동쪽으로 dx m."""
    doc = _doc(PRISM, {"a": {"px": _sq(outline * 2, outline)}}, **kw)
    lon, lat = xy5179_to_lonlat(ORIGIN[0] + dx, ORIGIN[1])
    doc["frame"] = {"anchorPx": [0, 0], "anchorLonLat": [float(lon), float(lat)], "rotationDeg": 90, "mPerPx": 0.5}
    doc["buildings"][0]["id"] = bid
    return doc


def test_each_site_has_its_own_plan_and_floor(tmp_path: Path):
    """단지마다 배치도(자리·축척·회전)와 1층 바닥 높이가 따로이고, 한 단지를 더해도 다른 단지는 그대로다."""
    slope = lambda x, y: np.asarray(x) * 0.1 + 50  # noqa: E731
    alone, _ = _apply(tmp_path, _doc(PRISM), ground=slope)
    _write(tmp_path, _second(replaces=["A"]), "s2")
    old = Building(key="A", footprint=box(195, -5, 205, 5), info={"id": "A"}, base_z=0, top_z=3, color=(1, 2, 3))
    got, rep = _apply(tmp_path, _doc(PRISM), [old], ground=slope)
    assert sorted(got) == ["d1", "d2"] and rep["replaced"] == ["A"]
    assert got["d1"].top_z == alone["d1"].top_z and got["d1"].base_z == alone["d1"].base_z
    assert got["d1"].footprint.equals(alone["d1"].footprint)
    assert got["d2"].top_z == pytest.approx(50 + 20 + 40, abs=0.01)  # 동쪽 200 m 는 20 m 높다
    x0, y0, x1, y1 = got["d2"].footprint.bounds
    assert (x0 + x1) / 2 == pytest.approx(200, abs=0.01)
    assert x1 - x0 == pytest.approx(10, abs=0.2) and y1 - y0 == pytest.approx(20, abs=0.2)  # 90° 돌아 있다
    assert [(s["id"], s["file"]) for s in rep["sites"]] == [(s, f"{DRAWINGS_DIR}/{s}.json") for s in ("s1", "s2")]
    assert {d["id"]: d["site"] for d in rep["drawn"]} == {"d1": "s1", "d2": "s2"}
    assert rep["overlapBetweenSites"] == []
    _write(tmp_path, _second(dx=5), "s2")
    assert _apply(tmp_path, _doc(PRISM))[1]["overlapBetweenSites"][0]["ids"] == ["d1", "d2"]


def test_sites_must_not_share_buildings(tmp_path: Path):
    _write(tmp_path, _doc(PRISM, replaces=["A"]))
    _write(tmp_path, _second(bid="d1"), "s2")
    with pytest.raises(ValueError, match="건물 id d1 가 두 단지"):
        load_drawings(tmp_path)
    _write(tmp_path, _second(replaces=["A"]), "s2")
    with pytest.raises(ValueError, match="replaces.*두 단지"):
        load_drawings(tmp_path)
    (tmp_path / OLD_DRAWINGS_FILE).write_text("{}", encoding="utf-8")  # 옛 자리의 파일은 말없이 지나치지 않는다
    with pytest.raises(ValueError, match="옮겨야"):
        load_drawings(tmp_path)


def test_region_build_draws_the_building(repo: Path):
    """동 제작: 도면 건물을 더하고 원자료 건물을 바꾼다. 경계 상자가 건물을 감싸고, 다시 만들어도 같다."""
    before = _build(repo, "before")
    assert "drawings" not in before.report["buildings"]
    doc = _doc([{"id": "p", "outline": "a", "z": [0, 60], "color": "#808080"}], {"a": {"px": _sq(40, 30, cx=-35, cy=40)}},
               height=60.0, replaces=["B2"])
    _write(repo / "regions" / "test-dong", doc)
    a, b = _build(repo, "a"), _build(repo, "b")
    assert a.build == b.build != before.build and a.files == b.files
    rep = a.report["buildings"]["drawings"]
    assert [d["id"] for d in rep["drawn"]] == ["d1"] and rep["replaced"] == ["B2"]
    assert any("도면 기반 건물" in e for e in a.report["estimates"])
    features = [f for p in _tiles(a) for n in _glb_arrays(p.read_bytes())[0]["nodes"]
                if n["name"] == "buildings" for f in n["extras"]["features"]]
    ids = [f["id"] for f in features]
    assert "d1" in ids and "B2" not in ids
    meta = json.loads((a.build_dir / "build.json").read_text(encoding="utf-8"))
    assert "seoul-eims-2009-9" in {s["id"] for s in meta["sources"]}
    # 단지를 하나 더 넣으면 새 빌드이고 두 단지가 함께 그려진다
    second = _second(dx=-35, bid="d2", outline=6)
    _write(repo / "regions" / "test-dong", second, "s2")
    c = _build(repo, "c")
    assert c.build != a.build
    assert {d["site"] for d in c.report["buildings"]["drawings"]["drawn"]} == {"s1", "s2"}
    second["source"] = "없는-자료"
    _write(repo / "regions" / "test-dong", second, "s2")
    with pytest.raises(ValueError, match="자료 대장"):
        _build(repo, "d")


def test_lotte_trial_matches_the_documents():
    """롯데 단지 시험 자료: 도면에서 읽지 않은 값(대지면적, 타워 폭의 축척)과 맞는지."""
    (ds,) = load_drawings(TRIAL)
    origin = tuple(ds.frame.anchor_5179())
    local = ds.frame.to_5179(ds.references["site"]) - origin
    assert Polygon(local).area == pytest.approx(87182.80, rel=0.01)  # 사업 개요의 대지면적
    buildings: list[Building] = []
    apply_drawings(buildings, [ds], origin, _flat)
    by = {b.key: b for b in buildings}
    assert len(by) == 4 and by["eia-2009-9-tower"].top_z == 555.0
    tower = ds.outlines["tower"]
    plan_width = np.ptp(tower[:, 0]) * ds.frame.m_per_px
    assert plan_width == pytest.approx(71.2, abs=1.0)  # 배치도의 타워 폭 ↔ 단면도의 폭
    v = np.vstack([m[0] for m, _ in by["eia-2009-9-tower"].solid])
    size = [np.ptp(v[np.abs(v[:, 2] - z) < 1e-6][:, 0]) for z in (140.5, 282.7, 428.8, 555.0)]
    assert all(a > b for a, b in zip(size, size[1:]))  # 위로 갈수록 얇아진다
    for i, a in enumerate(buildings):  # 건물끼리 바닥이 겹치지 않는다 (맞닿은 벽의 읽기 오차만)
        for b in buildings[i + 1:]:
            assert a.footprint.intersection(b.footprint).area < 0.01 * min(a.footprint.area, b.footprint.area)


def test_trial_is_separate_and_reproducible(repo: Path, monkeypatch, capsys):
    """시험 지도는 제작 상태·타일 폴더를 건드리지 않고, 같은 입력이면 같은 바이트가 나온다."""
    shutil.copytree(TRIAL, repo / "regions" / "_trials" / "lotte-jamsil")
    status = repo / "registers" / "production-status.json"
    had = status.read_bytes() if status.exists() else None
    monkeypatch.chdir(repo)
    digests = []
    for out in ("t1", "t2"):
        assert main(["trial", "lotte-jamsil", "--out", out]) == 0
        root = repo / out / "lotte-jamsil"
        digests.append({str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(root.rglob("*")) if p.is_file()})
        assert main(["verify", "--out", f"{out}/lotte-jamsil"]) == 0
    assert digests[0] == digests[1] and len(digests[0]) == 6
    assert (status.read_bytes() if status.exists() else None) == had
    assert not (repo / "data" / "build" / "tiles").exists()
    glb = next((repo / "t1").rglob("root.glb")).read_bytes()
    doc, nodes = _glb_arrays(glb)
    assert nodes["buildings"][0][:, 2].max() == pytest.approx(555.0, abs=0.01)
    assert np.all(nodes["terrain"][0][:, 2] == 0)
    names = {f["id"]: f for n in doc["nodes"] if n["name"] == "buildings" for f in n["extras"]["features"]}
    assert names["trial-lotte-ws"]["heightM"]["basis"] == "estimated"  # 높이 정보 없음
    with pytest.raises(SystemExit):
        main(["trial", "없는-시험"])
