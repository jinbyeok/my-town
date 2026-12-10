"""도로 시설물 (ADR-0014): 정밀도로지도 신호등 → 지주·가로대·등기구 모형과 시설 표."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import shapely

from mytown_pipeline.build import build_region
from mytown_pipeline.config import BuildParams, load_region
from mytown_pipeline.facilities import RED, GREEN, TrafficLights, _Mesh, assembly, heading_deg
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.sources import Feature
from mytown_pipeline.surface import RoadDirections

from .conftest import TO_LL, X0, Y0, fc, line_feature, poly_feature, square
from .test_build import _tiles

P = BuildParams()
ident = lambda g: g  # noqa: E731
EAST = RoadDirections([np.array([[-100.0, 0.0], [100.0, 0.0]])], 30.0)


def _pt(x, y, z, props):
    return Feature(shapely.Point(x, y), {**props, "_z": z})


def _lights(lights, posts, links=(), marks=(), directions=EAST):
    return TrafficLights(P).read(lights, posts, links, marks, ident, directions)


def test_mount_height_and_heading_from_source():
    posts = [_pt(0, -8, 60.0, {"id": "P1", "type": "1"})]
    link = Feature(shapely.LineString([[-60, -2], [-10, -2]]), {"id": "L1"})  # 동쪽으로 가는 차로
    cw = Feature(shapely.box(2, -7, 6, 7), {"kind": "5321"})  # 도로를 남북으로 건너는 횡단보도
    t = _lights([
        _pt(0, -2, 65.6, {"id": "S2", "type": "1", "postid": "P1", "linkid": "L1"}),  # 지주에서 6 m → 가로대
        _pt(0.4, -8, 62.9, {"id": "S1", "type": "11", "postid": "P1", "linkid": "L1"}),  # 지주 옆 → 보행
        _pt(30, 0, 70.0, {"id": "S3", "type": "9", "postid": None, "linkid": "L1"}),  # 지주 없음
        _pt(50, 0, 70.0, {"id": "S4", "type": "1", "postid": "P9", "linkid": "L404"}),  # 지주·링크를 못 찾음
    ], posts, [link], [cw])
    s = {x.id: x for x in t.signals}
    assert (s["S2"].mount, s["S2"].style) == ("arm", "horizontal")
    assert (s["S1"].mount, s["S1"].style) == ("post", "pedestrian")
    assert s["S2"].height == pytest.approx(5.6) and s["S2"].height_measured
    assert s["S1"].height == pytest.approx(2.9)
    assert heading_deg(s["S2"].facing) == 270.0  # 동쪽으로 오는 운전자를 바라봄 = 서쪽
    assert heading_deg(s["S1"].facing) == 0.0  # 횡단보도 건너편(북쪽)
    assert s["S3"].mount == "none" and not s["S3"].height_measured and s["S3"].height == P.signal_height_overhead_m
    assert s["S3"].heading_from == "link"
    assert s["S4"].heading_from == "road" and s["S4"].heading_basis == "missing"
    assert t.counts["postNotFound"] == 1
    info = {x.id: t.info(x) for x in t.signals}
    assert info["S2"]["name"] == {"value": "신호등", "basis": "source", "source": "vworld-2d:LT_P_C1TRAFFICLIGHT"}
    assert info["S2"]["detail"]["value"] == "유형 코드 1 · 차량 신호등 (가로형)(추정)"
    assert info["S1"]["detail"]["value"].endswith("보행 신호등(추정)") and info["S1"]["detail"]["basis"] == "estimated"
    assert info["S2"]["headingDeg"]["value"] == 270.0 and info["S2"]["headingDeg"]["source"] == "vworld-2d:LT_L_A2LINK"
    assert info["S4"]["headingDeg"]["value"] is None and info["S4"]["headingDeg"]["basis"] == "missing"
    assert info["S3"]["postId"]["basis"] == "missing" and "지주 ID가 없음" in info["S3"]["detail"]["note"]
    assert heading_deg(np.array([-1e-12, 1.0])) == 0.0
    # 그릴 단위: 지주 하나(달린 신호등 ID 순) + 지주 없는 신호등 하나씩
    groups = t.groups()
    assert [(p.id if p else None, [x.id for x in sigs]) for _, p, sigs in groups] == [
        ("P1", ["S1", "S2"]), (None, ["S3"]), (None, ["S4"])]


def test_boxes_face_outward_whatever_the_axes():
    m = _Mesh()
    m.box([0, 0, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1], (1, 2, 3), (0, 0, 0, 255), 0)  # 왼손 축
    v, n, tri = m.pos[0], m.nor[0], m.idx[0].reshape(-1, 3)
    for a, b, c in tri:
        normal = n[a]
        assert np.dot(np.cross(v[b] - v[a], v[c] - v[a]), normal) > 0  # 감긴 방향 = 바깥 법선
        assert np.dot(v[a], normal) > 0  # 중심(원점)에서 바깥쪽
    m.pole(np.array([0.0, 0.0]), 0.0, 5.0, 0.15, (0, 0, 0, 255), 0)
    v, n, tri = m.pos[1], m.nor[1], (m.idx[1] - len(m.pos[0])).reshape(-1, 3)
    for a, b, c in tri:
        assert np.dot(np.cross(v[b] - v[a], v[c] - v[a]), n[a]) > 0


def test_assembly_hangs_heads_and_shares_the_pole():
    posts = [_pt(0, -8, 60.0, {"id": "P1", "type": "1"})]
    link = Feature(shapely.LineString([[-60, -2], [-10, -2]]), {"id": "L1"})
    t = _lights([
        _pt(0, -2, 65.6, {"id": "S2", "type": "1", "postid": "P1", "linkid": "L1"}),
        _pt(0, 1, 65.6, {"id": "S3", "type": "1", "postid": "P1", "linkid": "L1"}),  # 같은 쪽 더 멀리
        _pt(0.4, -8, 62.9, {"id": "S1", "type": "11", "postid": "P1", "linkid": "L1"}),
    ], posts, [link])
    (_, post, sigs), = t.groups()
    mesh = _Mesh()
    fids = {s.id: k for k, s in enumerate(sigs)}
    top = assembly(mesh, post, sigs, fids, lambda x, y: 10.0)
    prim = mesh.primitive(3, len(sigs))
    pos, col, fid = prim.positions, prim.colors, prim.feature_ids
    assert set(np.unique(fid)) == {0.0, 1.0, 2.0}
    assert pos[:, 2].min() == pytest.approx(10.0 - 0.3)  # 지주는 지면 아래 30 cm부터
    assert top == pytest.approx(pos[:, 2].max())
    assert top > 10.0 + 5.6  # 가로대는 등기구 위
    # 가로형 빨간 등은 마주 선 운전자(서쪽에서 동쪽을 봄)의 왼쪽 = 북쪽
    is_red = (col == RED).all(axis=1)
    is_green = (col == GREEN).all(axis=1)
    head2 = fid == fids["S2"]
    assert pos[is_red & head2, 1].mean() > pos[is_green & head2, 1].mean()
    # 보행 신호등: 빨강이 위
    ped = fid == fids["S1"]
    assert pos[is_red & ped, 2].mean() > pos[is_green & ped, 2].mean()
    # 지주(밑동 근처 정점)는 ID 순 첫 신호등(S1) 것
    base = pos[:, 2] < 10.0
    assert set(fid[base]) == {fids["S1"]}


def _point(x, y, z, props):
    lon, lat = TO_LL.transform(x, y)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 9), round(lat, 9), z]},
            "properties": props}


def _add_signals(raw: Path):
    vdir = raw / "vworld"
    y = Y0 + 100
    files = {
        "LT_P_C6POSTPOINT.geojson": ("posts", fc([
            _point(X0 + 200, y - 9, 80.0, {"ID": "P1", "TYPE": "1"}),
            _point(X0 + 450, y - 9, 80.0, {"ID": "P2", "TYPE": "1"}),  # 이웃 동
        ])),
        "LT_P_C1TRAFFICLIGHT.geojson": ("trafficLights", fc([
            _point(X0 + 200, y - 3, 85.6, {"ID": "S2", "TYPE": "1", "POSTID": "P1", "LINKID": "L1"}),
            _point(X0 + 200.4, y - 9, 82.9, {"ID": "S1", "TYPE": "11", "POSTID": "P1", "LINKID": "L1"}),
            _point(X0 + 300, y, 86.0, {"ID": "S3", "TYPE": "9", "POSTID": None, "LINKID": "L1"}),
            _point(X0 + 450, y - 3, 85.6, {"ID": "S9", "TYPE": "1", "POSTID": "P2", "LINKID": "L1"}),
        ])),
        "LT_L_A2LINK.geojson": ("laneLinks", fc([
            line_feature([[X0 + 100, y - 2], [X0 + 190, y - 2]], {"ID": "L1"}),
        ])),
        "LT_C_B3SURFACEMARK.geojson": ("surfaceMarks", fc([
            poly_feature(square(X0 + 203, y - 8, 4, 16), {"TYPE": "5", "KIND": "5321"}),
        ])),
    }
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    for name, (role, data) in files.items():
        (vdir / name).write_text(json.dumps(data), encoding="utf-8")
        manifest["files"].append({"name": name, "role": role, "layer": name.removesuffix(".geojson")})
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_build_puts_owned_signals_in_a_facility_table(repo: Path):
    raw = repo / "data" / "raw" / "test-dong"
    _add_signals(raw)
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw")
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.files == b.files  # AG-05
    found = []
    for path in _tiles(a):
        data = path.read_bytes()
        doc = read_glb_json(data)
        for node in doc["nodes"]:
            if node["name"] != "facilities":
                continue
            ex = node["extras"]
            assert ex["kind"] == "facilities" and ex["schemaVersion"] == 8
            found += [f["id"] for f in ex["features"]]
            prim = doc["meshes"][node["mesh"]]["primitives"][0]
            assert "_FEATURE_ID_0" in prim["attributes"] and "COLOR_0" in prim["attributes"]
            assert doc["materials"][prim["material"]]["name"] == "facilities"
            # 타일 상자가 신호등 꼭대기까지 감싼다
            tile = json.loads((a.build_dir / "tileset.json").read_text(encoding="utf-8"))
            pos_acc = doc["accessors"][prim["attributes"]["POSITION"]]
            top = pos_acc["max"][1]  # glTF y = 위
            boxes = [t["boundingVolume"]["box"] for t in _leaves(tile["root"])
                     if t.get("content", {}).get("uri") == str(path.relative_to(a.build_dir)).replace("\\", "/")]
            assert boxes and boxes[0][2] + boxes[0][11] >= top
    assert sorted(found) == ["S1", "S2", "S3"]  # S9 는 지주가 이웃 동에 있어 이웃 동이 그린다
    r = a.report["facilities"]["trafficLights"]
    assert r["signals"] == 4 and r["inRegion"] == {"horizontal": 2, "pedestrian": 1}
    assert r["counts"]["height:measured"] == 3 and r["counts"]["heading:link"] == 3
    assert r["layers"]["laneLinks"] == "LT_L_A2LINK"
    assert r["postZMinusTerrainM"]["count"] == 1  # 이 동 소유 지주 P1 (시험 지형 약 84 m, 지주 높이값 80 m)
    assert any(e.startswith("신호등:") for e in a.report["estimates"])


def _leaves(t):
    yield t
    for c in t.get("children", []):
        yield from _leaves(c)


def test_points_keep_their_height(tmp_path: Path):
    from mytown_pipeline.sources import read_geojson_5179

    p = tmp_path / "pts.geojson"
    p.write_text(json.dumps(fc([_point(X0, Y0, 61.25, {"ID": "A"}), _point(X0 + 1, Y0, None, {"ID": "B"})])),
                 encoding="utf-8")
    p.write_text(p.read_text(encoding="utf-8").replace(", null]", "]"), encoding="utf-8")  # B 는 2차원 점
    a, b = read_geojson_5179(p)
    assert a.props["_z"] == 61.25 and "_z" not in b.props
    assert a.geom.x == pytest.approx(X0, abs=1e-3)

