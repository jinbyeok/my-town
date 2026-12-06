"""가로등·보안등 (ADR-0016): 재난안전데이터 공통POI 전국 자료 → 칸 색인 → 좌표 검사 → 등주 모형과 밤 불빛 원판.

시험 자료는 합성 값이다. 실제 시설이 아니며 배포물에 들어가지 않는다.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from pyproj import Transformer

from mytown_pipeline.build import build_region
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.lights import KINDS, LampRecord, LightSource, StreetLights, detect_crs
from mytown_pipeline.surface import RoadDirections

from .conftest import X0, Y0
from .test_build import _tiles

TO_3857 = Transformer.from_crs("EPSG:5179", "EPSG:3857", always_xy=True)
P = BuildParams()


def _row(sn, x, y, **extra):
    """EPSG:5179 좌표를 공통POI 응답처럼 EPSG:3857 문자열로."""
    mx, my = TO_3857.transform(x, y)
    return {"SN": sn, "XMAP_CRTS": f"{mx:.3f}", "YMAP_CRTS": f"{my:.3f}", **extra}


def _write_dataset(root: Path, dataset: str, rows: list[dict], per_page: int = 1000, complete: bool = True) -> Path:
    d = root / "data" / "raw" / "_shared" / "safetydata" / dataset
    (d / "pages").mkdir(parents=True, exist_ok=True)
    files = []
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)] or [[]]
    for n, chunk in enumerate(pages, 1):
        body = {"header": {"resultCode": "00"}, "totalCount": len(rows), "body": chunk}
        gz = gzip.compress(json.dumps(body, ensure_ascii=False).encode("utf-8"), mtime=0)
        name = f"pages/p{n:05d}.json.gz"
        (d / name).write_bytes(gz)
        files.append({"name": name, "sha256": hashlib.sha256(gz).hexdigest(), "count": len(chunk)})
    if not complete:
        files = files[:-1]
    manifest = {"format": 1, "source": "mois-safetydata-poi", "dataset": dataset, "api": "DSSP-IF-TEST",
                "numOfRows": per_page, "totalCount": len(rows), "pages": len(pages), "complete": complete,
                "firstFetchedOn": "2026-12-06", "lastFetchedOn": "2026-12-06", "fields": [], "files": files}
    (d / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return d


def test_detect_crs_by_value_range():
    assert detect_crs([127.1, 127.2], [37.4, 37.3]) == ("EPSG:4326", False)
    assert detect_crs([37.4], [127.1]) == ("EPSG:4326", True)
    assert detect_crs([14150000.0], [4495000.0]) == ("EPSG:3857", False)
    assert detect_crs([965000.0], [1932000.0]) == ("EPSG:5179", False)
    with pytest.raises(ValueError, match="판별"):
        detect_crs([200000.0], [500000.0])  # 중부원점 계열은 값만으로 구분할 수 없다


def test_index_splits_national_pages_into_cells(tmp_path: Path):
    rows = [_row(str(i), X0 + 10 * i, Y0 + 5) for i in range(1, 6)]
    rows += [_row("3", X0, Y0),  # 다른 쪽에 같은 번호가 다시 온 행 → 한 번만
             {"SN": "N1", "XMAP_CRTS": "", "YMAP_CRTS": None},  # 좌표 없음
             _row("FAR", X0 + 9000, Y0 + 9000, ROAD_NM_ADDR="먼 길 1")]
    _write_dataset(tmp_path, "streetlights", rows, per_page=3)
    src = LightSource.from_repo(tmp_path)
    ix = src.indexes[0]
    assert ix.status() == "stale"
    assert src.ensure() == {"streetlights": "ready", "securitylights": "missing"}
    meta = ix.meta()
    assert meta["settings"]["crs"] == "EPSG:3857"
    assert meta["settings"]["fieldsUsed"]["x"] == "xmap_crts"
    assert meta["counts"] == {"duplicateId": 1, "indexed": 6, "noCoordinates": 1, "read": 8}
    recs, hashes = ix.read((X0 - 10, Y0 - 10, X0 + 100, Y0 + 100))
    assert [r.id for r in recs] == ["1", "2", "3", "4", "5"]
    assert recs[0].x == pytest.approx(X0 + 10, abs=0.01) and recs[0].y == pytest.approx(Y0 + 5, abs=0.01)
    assert recs[0].api == "DSSP-IF-TEST"
    assert any(k.startswith("safetydata/streetlights/cells/") for k in hashes)
    # 같은 입력이면 같은 색인 (AG-05)
    before = {p.name: p.read_bytes() for p in ix.cells_dir.iterdir()}
    ix.build()
    assert {p.name: p.read_bytes() for p in ix.cells_dir.iterdir()} == before


def test_incomplete_download_is_not_used(tmp_path: Path):
    _write_dataset(tmp_path, "securitylights", [_row(str(i), X0, Y0 + i) for i in range(5)], per_page=2, complete=False)
    src = LightSource.from_repo(tmp_path)
    assert src.ensure()["securitylights"] == "incomplete"
    lamps, hashes, status = src.read((X0 - 10, Y0 - 10, X0 + 10, Y0 + 10))
    assert lamps == {} and hashes == {} and status["securitylights"] == "incomplete"


def _rec(kind, rid, x, y):
    return LampRecord(rid, kind, x, y, None, None, "DSSP-IF-TEST")


def test_coordinate_check_merge_and_facing():
    street, security = KINDS
    road = shapely.LineString([(-200, 0), (200, 0)])
    roads = road.buffer(6.0)  # 도로 면 폭 12 m
    footprints = shapely.box(20, 20, 60, 40)
    recs = {
        "streetlights": [_rec(street, f"S{i}", 10.0 * i, 9.0) for i in range(10)]  # 도로 북쪽 3 m
        + [_rec(street, "S0b", 0.2, 9.0),  # 같은 등주를 두 번 실음 → 하나만
           _rec(street, "IN", 30.0, 30.0),  # 건물 안 → 놓지 않음 (10개 중 1개라 검사는 통과)
           _rec(street, "MID", -50.0, 0.0)],  # 도로 면 안 → 방향 모름
        "securitylights": [_rec(security, "B1", 10.5, 9.0),  # 가로등과 같은 자리 → 가로등만
                           _rec(security, "B2", 80.0, -10.0)],  # 도로 남쪽 4 m
    }
    owned = lambda x, y: np.ones(len(x), dtype=bool)  # noqa: E731
    dirs = RoadDirections([np.array(road.coords)], 30.0)
    s = StreetLights(P).read(recs, (0.0, 0.0), owned, [road], footprints, roads, dirs)
    ids = [l.id for l in s.lamps]
    assert ids == ["MID", "S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "B2"]
    assert s.counts["streetLight:insideBuilding"] == 1
    assert s.counts["streetLight:mergedSamePlace"] == 1
    assert s.counts["securityLight:sameAsStreetLight"] == 1
    assert s.checks["streetlights"]["passed"] and s.checks["streetlights"]["centerlineM"]["median"] == 9.0
    lamp = {l.id: l for l in s.lamps}
    assert lamp["S3"].facing == pytest.approx([0.0, -1.0])  # 남쪽 도로 위로
    assert lamp["S3"].heading_basis == "estimated" and lamp["S3"].height == P.streetlight_height_m
    assert lamp["B2"].facing == pytest.approx([0.0, 1.0]) and lamp["B2"].arm == P.securitylight_arm_m
    assert lamp["MID"].heading_basis == "missing"
    info = s.info(lamp["S3"])
    assert info["kind"] == "streetLight"
    assert info["name"] == {"value": "가로등", "basis": "source", "source": "mois-safetydata-poi:DSSP-IF-TEST"}
    assert info["headingDeg"]["value"] == 180.0 and info["heightM"]["basis"] == "estimated"
    assert info["address"]["basis"] == "missing"


def test_points_mostly_inside_buildings_are_not_placed():
    street = KINDS[0]
    road = shapely.LineString([(-200, 0), (200, 0)])
    footprints = shapely.box(-100, 20, 100, 60)
    recs = {"streetlights": [_rec(street, f"G{i}", 10.0 * i - 50, 40.0) for i in range(8)]  # 건물 대표점 같은 자리
            + [_rec(street, "OK", 0.0, 8.0)]}
    s = StreetLights(P).read(recs, (0.0, 0.0), lambda x, y: np.ones(len(x), dtype=bool), [road], footprints,
                             road.buffer(6.0), None)
    assert s.lamps == []
    c = s.checks["streetlights"]
    assert not c["passed"] and "건물 안" in c["reason"] and c["insideBuildingRatio"] == pytest.approx(8 / 9, abs=1e-3)
    assert s.counts["streetLight:rejectedByCheck"] == 9


def test_build_places_owned_lamps_with_lenses_and_light_pools(repo: Path):
    # 시험로(y = Y0+100, 폭 12 m) 북쪽 보도에 가로등 10개, 건물 가동(X0+50~80, Y0+50~70) 안에 1개, 이웃동에 1개
    lamps = [_row(f"L{i:02d}", X0 + 20 + 35 * i, Y0 + 109, ROAD_NM_ADDR="경기도 성남시 분당구 시험로 1")
             for i in range(10)]
    lamps += [_row("INSIDE", X0 + 60, Y0 + 60), _row("NEIGHBOR", X0 + 450, Y0 + 109)]
    _write_dataset(repo, "streetlights", lamps)
    _write_dataset(repo, "securitylights", [_row("SEC1", X0 + 20.4, Y0 + 109), _row("SEC2", X0 + 150 + 9, Y0 + 200)])
    src = LightSource.from_repo(repo)
    src.ensure()
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw", lights=src)
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.files == b.files  # AG-05
    rep = a.report["facilities"]["streetLights"]
    assert rep["inRegion"] == {"securityLight": 1, "streetLight": 10}
    assert rep["counts"]["streetLight:insideBuilding"] == 1
    assert rep["counts"]["securityLight:sameAsStreetLight"] == 1
    assert rep["data"]["streetlights"]["crs"] == "EPSG:3857"
    assert any(k.startswith("safetydata/streetlights/cells/") for k in a.report["rawFiles"])
    assert any("가로등·보안등" in e for e in a.report["estimates"])
    features, node_kinds = [], set()
    for path in _tiles(a):
        doc = read_glb_json(path.read_bytes())
        assert [m["name"] for m in doc["materials"]][4:] == ["lamps", "light-pools"]
        for node in doc["nodes"]:
            ex = node.get("extras") or {}
            node_kinds.add(ex.get("kind"))
            if ex.get("kind") == "facilities":
                assert ex["schemaVersion"] == 4
                features += ex["features"]
            if ex.get("kind") == "lightPools":
                prim = doc["meshes"][node["mesh"]]["primitives"][0]
                assert doc["materials"][prim["material"]]["name"] == "light-pools"
                assert "COLOR_0" in prim["attributes"] and "_FEATURE_ID_0" not in prim["attributes"]
    assert {"facilities", "lamps", "lightPools"} <= node_kinds
    by_id = {f["id"]: f for f in features}
    assert sorted(by_id) == [f"L{i:02d}" for i in range(10)] + ["SEC2"]
    assert by_id["L03"]["kind"] == "streetLight" and by_id["L03"]["headingDeg"]["value"] == 180.0
    assert by_id["L03"]["address"]["value"] == "경기도 성남시 분당구 시험로 1"
    assert by_id["SEC2"]["kind"] == "securityLight"
    # 원경·중간 단계에는 넣지 않는다 (모바일 예산)
    for path in _tiles(a, prefix="m"):
        doc = read_glb_json(path.read_bytes())
        assert not any((n.get("extras") or {}).get("kind") in ("lamps", "lightPools") for n in doc["nodes"])
    assert any(s["id"] == "mois-safetydata-poi" for s in json.loads((a.build_dir / "build.json").read_text(encoding="utf-8"))["sources"])
