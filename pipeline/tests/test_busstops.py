"""버스 정류소 (ADR-0020): 받은 칸 읽기, 좌표 검사·방향, 동 제작의 시설 표·재현성·출처.

정류소 자료는 시험용 합성 값이다 (실제 정류소가 아님).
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
from mytown_pipeline.busstops import BusStops, BusStopSource, StopRecord
from mytown_pipeline.cli import main
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.surface import RoadDirections

from .conftest import X0, Y0
from .test_build import _tiles

P = BuildParams()
TO_LL = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)
SHARED = "data/raw/_shared/gbis/stations"


def _stop(sid, x, y, name=None, number=None, center="N"):
    lon, lat = TO_LL.transform(x, y)
    return {"stationId": sid, "stationName": name or f"정류소{sid}", "mobileNo": f" {number or sid[-5:]}",
            "centerYn": center, "regionName": "성남", "x": round(lon, 7), "y": round(lat, 7), "distance": 100}


def _write_cells(root: Path, cells: dict[str, list[dict]], regions: dict[str, list[str]], fetched="2026-12-08",
                 manifest_cells: dict | None = None) -> Path:
    """칸 응답(경기버스정보 모양)을 gzip 으로 쓰고 manifest 를 만든다. regions: {법정동 코드: [칸 이름]}."""
    d = root / SHARED
    (d / "cells").mkdir(parents=True, exist_ok=True)
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8")) if (d / "manifest.json").exists() else {
        "format": 1, "source": "gg-bus-stations", "cells": {}, "regions": {}}
    for name, rows in cells.items():
        body = {"response": {"comMsgHeader": "", "msgHeader": {"resultCode": 0 if rows else 4},
                             "msgBody": {"busStationAroundList": rows} if rows else None}}
        gz = gzip.compress(json.dumps(body, ensure_ascii=False).encode("utf-8"), mtime=0)
        (d / "cells" / f"{name}.json.gz").write_bytes(gz)
        m["cells"][name] = {"sha256": hashlib.sha256(gz).hexdigest(), "count": len(rows), "fetchedOn": fetched}
    if manifest_cells is not None:
        m["cells"] = manifest_cells
    for code, names in regions.items():
        m["regions"][code] = {"id": code, "cells": names}
    (d / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return d


# 시험동(41135999): 시험로(y = Y0+100, 폭 12 m) 북쪽 길가 6곳·남쪽 길가 4곳, 건물 B1(X0+200~220, Y0+120~140)
# 한가운데 1곳과 가장자리에 걸친 1곳, 이웃동 길가 1곳
NORTH = [_stop(f"2000001{k:02d}", X0 + 30 + 50 * k, Y0 + 110) for k in range(6)]
SOUTH = [_stop(f"2000002{k:02d}", X0 + 60 + 80 * k, Y0 + 90) for k in range(4)]
DEEP = _stop("200000301", X0 + 210, Y0 + 130, name="건물안")
EDGE = _stop("200000302", X0 + 202, Y0 + 125, name="건물가장자리")
NEIGHBOR = _stop("200000401", X0 + 450, Y0 + 110, name="이웃동")


def _standard(repo: Path) -> None:
    dup = dict(NORTH[0], stationName="겹친칸의같은정류소")  # 조회 반경이 겹친 이웃 칸에서 같은 정류소가 다시 온다
    _write_cells(repo, {"20330_7420": NORTH[:3] + SOUTH[:2] + [DEEP], "20331_7420": [dup] + NORTH[3:] + SOUTH[2:] + [EDGE],
                        "20332_7420": [NEIGHBOR], "20330_7421": []},
                 {"41135999": ["20331_7420", "20330_7420", "20330_7421"], "41135998": ["20332_7420"]})


def test_read_cells_dedupes_overlap_in_cell_order_and_sorts_by_id(tmp_path: Path):
    _standard(tmp_path)
    data = BusStopSource.from_repo(tmp_path).read("41135999")
    assert data.status == "ready"
    ids = [r.id for r in data.records]
    assert ids == sorted(ids, key=int) and len(ids) == 12  # 칸 범위의 정류소 (동 밖 거르기는 빌드가 한다)
    first = next(r for r in data.records if r.id == NORTH[0]["stationId"])
    assert first.name == NORTH[0]["stationName"]  # 칸 이름 순으로 앞 칸(20330_7420)의 것
    assert first.number == NORTH[0]["mobileNo"].strip() and first.center is False and first.area == "성남"
    assert data.counts["repeatedInOverlap"] == 1
    assert data.coverage == "cells:3:2026-12-08~2026-12-08" and data.fetched_on == "2026-12-08"
    assert BusStopSource.from_repo(tmp_path).fetched_regions() == ["41135998", "41135999"]
    assert BusStopSource.from_repo(tmp_path).read("41135997").status == "notFetched"
    assert BusStopSource(tmp_path / "nowhere").read("41135999").status == "missing"


def test_rows_without_id_or_coordinates_are_dropped(tmp_path: Path):
    bad = [dict(NORTH[0], stationId=None), dict(NORTH[1], x="0"), dict(NORTH[2], x=200.0, y=10.0), NORTH[3]]
    _write_cells(tmp_path, {"1_1": bad}, {"41135999": ["1_1"]})
    data = BusStopSource.from_repo(tmp_path).read("41135999")
    assert [r.id for r in data.records] == [NORTH[3]["stationId"]]
    assert data.counts["noId"] == 1 and data.counts["noCoordinates"] == 1 and data.counts["outOfKorea"] == 1


def test_incomplete_missing_file_and_hash_mismatch_are_not_used(tmp_path: Path):
    d = _write_cells(tmp_path, {"1_1": NORTH}, {"41135999": ["1_1", "1_2"]})
    assert BusStopSource.from_repo(tmp_path).read("41135999").status == "incomplete"
    _write_cells(tmp_path, {"1_2": []}, {})
    assert BusStopSource.from_repo(tmp_path).read("41135999").status == "ready"
    (d / "cells" / "1_2.json.gz").unlink()
    assert BusStopSource.from_repo(tmp_path).read("41135999").status == "filesMissing"
    _write_cells(tmp_path, {"1_2": []}, {})
    (d / "cells" / "1_1.json.gz").write_bytes(gzip.compress(b"{}", mtime=0))
    data = BusStopSource.from_repo(tmp_path).read("41135999")
    assert data.status == "error" and "해시" in data.note and data.records == []
    assert BusStopSource.hashes(data, []) == {}


def _rec(sid, x, y, center=None):
    return StopRecord(sid, f"정류소{sid}", sid, center, "성남", x, y)


def test_coordinate_check_and_facing():
    road = shapely.LineString([(-200, 0), (200, 0)])
    carriage = road.buffer(6.0)
    footprints = shapely.box(-100, 20, -60, 60)
    recs = [_rec(f"N{k}", -150 + 40 * k, 10.0) for k in range(6)] + [_rec("S0", 30.0, -9.0)]
    recs += [_rec("IN", -80.0, 40.0), _rec("EDGE", -99.0, 40.0), _rec("LANE", 50.0, 4.0, center=True),
             _rec("MID", 90.0, 0.0, center=True)]
    s = BusStops(P).read(recs, (0.0, 0.0), [road], footprints, carriage, RoadDirections([np.array(road.coords)], 30.0))
    assert s.check["passed"] and s.check["deepInsideBuildingRatio"] == pytest.approx(1 / 11, abs=1e-3)
    by_id = {st.id: st for st in s.stops}
    assert "IN" not in by_id and "EDGE" not in by_id
    assert s.counts["insideBuilding"] == 1 and s.counts["insideBuildingEdge"] == 1
    assert s.counts["placed"] == 9 and s.counts["centerLane"] == 2
    info = {k: s.info(st) for k, st in by_id.items()}
    assert info["N0"]["headingDeg"] == {"value": 180.0, "basis": "estimated", "note": info["N0"]["headingDeg"]["note"]}
    assert info["S0"]["headingDeg"]["value"] == 0.0
    # 차도 가장자리 안쪽 2 m 에 찍힌 점은 길가 정류소로 보고 차도 안쪽(남쪽)을 향한다
    assert info["LANE"]["headingDeg"]["value"] == 180.0 and "차도 안쪽" in info["LANE"]["headingDeg"]["note"]
    # 차도 한가운데(중앙차로)는 방향을 모른다
    assert info["MID"]["headingDeg"]["basis"] == "missing" and info["MID"]["headingDeg"]["value"] is None
    assert info["MID"]["detail"]["value"].startswith("버스 정류소 (중앙차로)")
    assert info["N0"]["kind"] == "busStop" and info["N0"]["stopNo"]["value"] == "N0"
    assert info["N0"]["heightM"] == {**info["N0"]["heightM"], "value": P.busstop_sign_height_m, "basis": "estimated"}


def test_sign_is_large_blue_with_bus_glyph_on_both_faces():
    """표지는 지도 기호: 0.9 m 청색 표지판 앞뒤 두 면에 흰 버스 그림, 높이는 가정값 (ADR-0020 결정 5)."""
    from mytown_pipeline.busstops import MARK_COLOR, POLE_R, SIGN, SIGN_COLOR, Stop, stop_assembly
    from mytown_pipeline.facilities import _Mesh

    stop = Stop("S", None, None, None, None, np.array([10.0, 20.0]), P.busstop_sign_height_m, facing=np.array([0.0, -1.0]))
    mesh = _Mesh()
    top = stop_assembly(mesh, stop, 7, lambda x, y: 50.0)
    pos, nor, col = np.vstack(mesh.pos), np.vstack(mesh.nor), np.vstack(mesh.col)
    assert top == pytest.approx(50.0 + P.busstop_sign_height_m + 0.05) and P.busstop_sign_height_m >= 3.0
    assert set(np.concatenate(mesh.fid).tolist()) == {7.0}
    blue = (col == SIGN_COLOR).all(axis=1)
    # 표지판: 가로(동서) 0.9 m, 윗변이 표지 높이
    sign_x = pos[blue & (pos[:, 2] > 50.0 + P.busstop_sign_height_m - SIGN[1] - 1e-6), 0]
    assert sign_x.max() - sign_x.min() == pytest.approx(SIGN[0]) and SIGN[0] >= 0.9
    assert pos[:, 2].max() == pytest.approx(50.0 + P.busstop_sign_height_m)
    # 흰 버스 그림이 표지판의 앞면(남, 차도 쪽)과 뒷면(북) 모두에서 판보다 앞으로 나와 있다
    sign_front, sign_back = 20.0 - POLE_R - SIGN[2], 20.0 - POLE_R  # 판은 지주의 차도 쪽(남) 면에 붙어 있다
    on_sign = pos[:, 2] > 50.0 + P.busstop_sign_height_m - SIGN[1] - 1e-6
    assert np.isclose(pos[blue & on_sign & (nor[:, 1] < -0.5), 1], sign_front).any()
    white = (col == MARK_COLOR).all(axis=1)
    front = pos[white & on_sign & (nor[:, 1] < -0.5), 1]
    back = pos[white & on_sign & (nor[:, 1] > 0.5), 1]
    assert front.size and back.size and front.max() < sign_front and back.min() > sign_back
    # 같은 입력이면 같은 정점 (AG-05)
    again = _Mesh()
    stop_assembly(again, stop, 7, lambda x, y: 50.0)
    assert np.array_equal(np.vstack(again.pos), pos)


def test_check_rejects_dong_whose_points_are_far_from_roads():
    road = shapely.LineString([(-200, 0), (200, 0)])
    recs = [_rec(f"F{k}", -150 + 50 * k, 40.0) for k in range(6)]
    s = BusStops(P).read(recs, (0.0, 0.0), [road], None, road.buffer(6.0), None)
    assert s.stops == [] and not s.check["passed"] and "도로중심선" in s.check["reason"]
    assert s.counts["rejectedByCheck"] == 6
    # 점이 5개보다 적으면 동 단위 판정을 하지 않는다
    few = BusStops(P).read(recs[:3], (0.0, 0.0), [road], None, road.buffer(6.0), None)
    assert few.check["passed"] and len(few.stops) == 3


def _stop_features(result) -> list[dict]:
    out = []
    for path in _tiles(result):
        for node in read_glb_json(path.read_bytes())["nodes"]:
            ex = node.get("extras") or {}
            if ex.get("kind") == "facilities":
                assert ex["schemaVersion"] == 9
                out += [f for f in ex["features"] if f["kind"] == "busStop"]
    return out


def test_build_places_owned_stops_reproducibly_with_sources(repo: Path):
    _standard(repo)
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw", bus_stops=BusStopSource.from_repo(repo))
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.files == b.files  # AG-05
    rep = a.report["facilities"]["busStops"]
    assert rep["inRegion"] == 10 and rep["check"]["passed"]
    assert rep["counts"]["insideBuilding"] == 1 and rep["counts"]["insideBuildingEdge"] == 1
    assert rep["data"]["status"] == "ready" and rep["data"]["coverage"] == "cells:3:2026-12-08~2026-12-08"
    assert {"gbis/stations/coverage", "gbis/stations/records"} <= set(a.report["rawFiles"])
    assert any(e.startswith("버스 정류소:") for e in a.report["estimates"])
    feats = _stop_features(a)
    by_id = {f["id"]: f for f in feats}
    assert sorted(by_id) == sorted(s["stationId"] for s in NORTH + SOUTH)
    north = by_id[NORTH[2]["stationId"]]
    assert north["name"] == {"value": NORTH[2]["stationName"], "basis": "source", "source": "gg-bus-stations:getBusStationAroundListv2"}
    assert north["stopNo"]["value"] == NORTH[2]["mobileNo"].strip()
    assert north["headingDeg"]["value"] == 180.0 and by_id[SOUTH[1]["stationId"]]["headingDeg"]["value"] == 0.0
    # 중간 단계·원경에는 넣지 않는다
    for path in _tiles(a, prefix="m"):
        assert not any((n.get("extras") or {}).get("kind") == "facilities" for n in read_glb_json(path.read_bytes())["nodes"])
    sources = json.loads((a.build_dir / "build.json").read_text(encoding="utf-8"))["sources"]
    entry = [s for s in sources if s["id"] == "gg-bus-stations"]
    assert len(entry) == 1 and entry[0]["referenceDate"] == "2026-12-08"


def test_fetching_other_dongs_does_not_change_this_build(repo: Path):
    _standard(repo)
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out")
    a = build_region(region, bus_stops=BusStopSource.from_repo(repo), **kw)
    _write_cells(repo, {"20340_7420": [_stop("200000501", X0 + 900, Y0 + 110)]}, {"41135997": ["20340_7420"]},
                 fetched="2026-12-09")
    b = build_region(region, bus_stops=BusStopSource.from_repo(repo), **kw)
    assert b.build == a.build and b.reused
    # 이 동의 칸을 다시 받아 정류소가 바뀌면 다시 만든다
    _write_cells(repo, {"20330_7421": [_stop("200000601", X0 + 330, Y0 + 90)]}, {}, fetched="2026-12-09")
    c = build_region(region, bus_stops=BusStopSource.from_repo(repo), **kw)
    assert c.build != a.build and c.report["facilities"]["busStops"]["inRegion"] == 11
    # 자료 없이 만든 빌드는 정류소가 없다
    d = build_region(region, **kw)
    assert d.build != a.build and d.report["facilities"]["busStops"]["inRegion"] == 0
    assert d.report["facilities"]["busStops"]["data"]["status"].startswith("없음")


def test_build_skips_stops_of_dong_with_unfinished_download(repo: Path):
    _write_cells(repo, {"20330_7420": NORTH + SOUTH}, {"41135999": ["20330_7420", "20331_7420"]})
    region = load_region(repo / "regions" / "test-dong")
    r = build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out",
                     bus_stops=BusStopSource.from_repo(repo))
    rep = r.report["facilities"]["busStops"]
    assert rep["inRegion"] == 0 and rep["data"]["status"] == "incomplete"
    assert any("받은 자료를 쓰지 못해" in e for e in r.report["estimates"])
    assert not any(k.startswith("gbis/") for k in r.report["rawFiles"])


def test_cli_bus_stops_none(repo: Path, monkeypatch):
    _standard(repo)
    monkeypatch.chdir(repo)
    assert main(["build", "--region", "regions/test-dong", "--contours", "none", "--jobs", "1"]) == 0
    status = json.loads((repo / "registers" / "production-status.json").read_text(encoding="utf-8"))
    with_stops = status["regions"]["test-dong"]["build"]
    report = json.loads((repo / "registers" / "reports" / "test-dong" / f"{with_stops}.json").read_text(encoding="utf-8"))
    assert report["facilities"]["busStops"]["inRegion"] == 10
    assert main(["build", "--region", "regions/test-dong", "--contours", "none", "--jobs", "1",
                 "--bus-stops", "none"]) == 0
    status = json.loads((repo / "registers" / "production-status.json").read_text(encoding="utf-8"))
    assert status["regions"]["test-dong"]["build"] != with_stops
