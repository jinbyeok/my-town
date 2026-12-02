from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np
import pytest

from mytown_pipeline.build import build_region
from mytown_pipeline.cli import main
from mytown_pipeline.config import load_region
from mytown_pipeline.gltf import read_glb_json
from mytown_pipeline.release import assemble_release
from mytown_pipeline.sources import Dem

from .conftest import X0, Y0


def _build(repo: Path, out: str = "out", region_id: str = "test-dong", **kw):
    region = load_region(repo / "regions" / region_id)
    return build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / out, **kw)


def _release(repo: Path, results, out: str = "out"):
    return assemble_release(repo, repo / out, {r.entry["id"]: r.build for r in results})


def _glb_arrays(data: bytes):
    """시험용: GLB 의 노드별 (POSITION, indices) 배열 (glTF 좌표 → 지역 동·북·위)."""
    doc = read_glb_json(data)
    jl = struct.unpack_from("<I", data, 12)[0]
    bin_off = 20 + jl + 8
    out = {}
    for node in doc["nodes"]:
        prim = doc["meshes"][node["mesh"]]["primitives"][0]

        def arr(i, comps):
            acc = doc["accessors"][i]
            bv = doc["bufferViews"][acc["bufferView"]]
            dt = {5126: "<f4", 5123: "<u2", 5125: "<u4"}[acc["componentType"]]
            a = np.frombuffer(data, dt, acc["count"] * comps, bin_off + bv["byteOffset"])
            return a.reshape(-1, comps) if comps > 1 else a

        pos = arr(prim["attributes"]["POSITION"], 3).astype(np.float64)
        enu = np.column_stack([pos[:, 0], -pos[:, 2], pos[:, 1]])
        out[node["name"]] = (enu, arr(prim["indices"], 1).astype(np.int64))
    return doc, out


def _tiles(result):
    ts = json.loads((result.build_dir / "tileset.json").read_text(encoding="utf-8"))
    return [result.build_dir / t["content"]["uri"] for t in ts["root"]["children"][0]["children"]]


def test_release_structure(repo: Path):
    result = _build(repo)
    release, manifest = _release(repo, [result])
    out = repo / "out"
    assert json.loads((out / "current.json").read_text(encoding="utf-8"))["release"] == release
    rel_dir = out / "releases" / release
    assert json.loads((rel_dir / "release.json").read_text(encoding="utf-8")) == manifest
    region = manifest["regions"][0]
    assert region["status"] == "공개" and region["code"] == "41135999"
    assert region["tileset"] == f"../../regions/test-dong/{result.build}/tileset.json"
    assert result.build == "b" + result.report["inputsHash"][:10]
    assert {s["id"] for s in manifest["sources"]} == {"vworld-2d", "ngii-dem"}
    o = region["origin5179"]
    assert o[0] % 256 == 0 and o[1] % 256 == 0, "원점은 타일 크기 배수"

    ts_path = (rel_dir / region["tileset"]).resolve()
    tileset = json.loads(ts_path.read_text(encoding="utf-8"))
    assert tileset["asset"]["version"] == "1.1"
    mid = tileset["root"]["children"][0]
    assert tileset["root"]["content"]["uri"] == "far.glb" and mid["content"]["uri"] == "root.glb"
    children = mid["children"]
    assert children, "근경 타일이 있어야 한다"
    for tile in [tileset["root"], mid, *children]:
        assert len(tile["boundingVolume"]["box"]) == 12
        read_glb_json((ts_path.parent / tile["content"]["uri"]).read_bytes())
    # 타일 이름 = 전역 번호
    for t in children:
        i, j = map(int, Path(t["content"]["uri"]).stem.split("_"))
        cx, cy = t["boundingVolume"]["box"][:2]
        assert (i + 0.5) * 256 == cx + o[0] and (j + 0.5) * 256 == cy + o[1]


def test_buildings_only_inside_region_with_basis(repo: Path):
    result = _build(repo)
    feats = []
    for path in _tiles(result):
        doc = read_glb_json(path.read_bytes())
        for node in doc["nodes"]:
            if node.get("extras", {}).get("kind") == "buildings":
                prim = doc["meshes"][node["mesh"]]["primitives"][0]
                count = prim["extensions"]["EXT_mesh_features"]["featureIds"][0]["featureCount"]
                assert count == len(node["extras"]["features"])
                feats.extend(node["extras"]["features"])
    by_id = {f["id"]: f for f in feats}
    assert set(by_id) == {"B1", "B2"}, "동 경계 밖 건물(OUT)은 공개 범위에 없어야 한다"
    b2 = by_id["B2"]
    assert b2["floors"] == {"value": 15, "basis": "source", "source": "vworld-2d:LT_C_SPBD"}
    assert b2["heightM"]["basis"] == "estimated" and b2["heightM"]["value"] == 45.0
    b1 = by_id["B1"]
    assert b1["name"]["basis"] == "missing"
    assert b1["heightM"]["basis"] == "estimated" and "1층" in b1["heightM"]["note"]
    assert b1["tenants"] == {"value": None, "basis": "missing"}


def test_building_base_follows_slope(repo: Path):
    result = _build(repo)
    report = result.report
    assert report["dem"]["missingSamples"] == 0
    assert report["buildings"]["heightEstimatedFromFloors"] == 1
    assert report["roads"]["width_source"] == 1 and report["roads"]["width_default"] == 1


def test_reproducible_outputs(repo: Path):
    """AG-05: 같은 입력이면 모든 산출물이 바이트 단위로 같다."""
    a = _build(repo, out="out_a")
    b = _build(repo, out="out_b")
    assert a.build == b.build
    assert a.files == b.files
    again = _build(repo, out="out_a")
    assert again.reused and again.build == a.build


def test_search_index_marks_planned_regions(repo: Path):
    result = _build(repo)
    release, manifest = _release(repo, [result])
    index = json.loads((repo / "out" / "releases" / release / "search-index.json").read_text(encoding="utf-8"))
    status = {e["name"]: e["status"] for e in index["entries"]}
    assert status == {"시험동": "공개", "이웃동": "공개 예정"}, "같은 시 밖 지역은 색인에 넣지 않는다"


def test_city_config_adds_city_and_district_entries(repo: Path):
    (repo / "regions" / "_cities").mkdir()
    (repo / "regions" / "_cities" / "test.json").write_text(json.dumps({
        "id": "test", "name": "성남시", "parents": ["경기도"], "codePrefix": "4113",
        "districts": {"41135": "bundang"}}, ensure_ascii=False), encoding="utf-8")
    result = _build(repo)
    release, _ = _release(repo, [result])
    index = json.loads((repo / "out" / "releases" / release / "search-index.json").read_text(encoding="utf-8"))
    by_name = {e["name"]: e for e in index["entries"]}
    assert by_name["성남시"]["kind"] == "시" and by_name["성남시"]["regionIds"] == ["test-dong"]
    assert by_name["분당구"]["kind"] == "구" and by_name["분당구"]["status"] == "공개"


def test_neighbouring_regions_tile_without_gaps_or_overlaps(repo: Path, neighbor: Path):
    """따로 제작한 이웃 동의 지형 칸이 겹치지 않고, 두 동을 합친 범위를 빈틈없이 덮는다."""
    a = _build(repo)
    b = _build(repo, region_id="neighbor-dong")
    step = 16.0
    cells = {}
    heights = {}
    for res in (a, b):
        ox, oy, _ = res.entry["origin5179"]
        got = set()
        for path in _tiles(res):
            _, arrays = _glb_arrays(path.read_bytes())
            if "terrain" not in arrays:
                continue
            pos, idx = arrays["terrain"]
            pos = pos + [ox, oy, 0]
            tri = pos[idx].reshape(-1, 3, 3)
            cen = tri[:, :, :2].mean(axis=1)
            got |= {(int(x // step), int(y // step)) for x, y in cen}
            for x, y, z in pos:
                key = (round(x, 3), round(y, 3))
                if key in heights:
                    assert abs(heights[key] - z) < 1e-3, "같은 위치의 정점은 같은 높이"
                heights[key] = z
        cells[res.entry["id"]] = got
    assert not (cells["test-dong"] & cells["neighbor-dong"]), "두 동이 같은 칸을 그리면 안 된다"
    union = cells["test-dong"] | cells["neighbor-dong"]
    # 두 동을 합친 사각형(X0..X0+700, Y0..Y0+300)의 모든 칸 중심이 덮여야 한다
    for i in range(int(X0 // step), int((X0 + 700) // step)):
        for j in range(int(Y0 // step), int((Y0 + 300) // step)):
            cx, cy = (i + 0.5) * step, (j + 0.5) * step
            if X0 < cx < X0 + 700 and Y0 < cy < Y0 + 300:
                assert (i, j) in union, (i, j)


def test_missing_dem_needs_explicit_flag(repo: Path):
    for p in (repo / "data" / "raw" / "test-dong" / "ngii-dem").iterdir():
        p.unlink()
    with pytest.raises(FileNotFoundError):
        _build(repo)
    result = _build(repo, allow_missing_dem=True)
    release, manifest = _release(repo, [result])
    assert "devOnly" in manifest
    assert {s["id"] for s in manifest["sources"]} == {"vworld-2d"}


def test_dem_bilinear_sampling(repo: Path):
    dem = Dem.from_directory(repo / "data" / "raw" / "test-dong" / "ngii-dem")
    x = np.array([X0 + 12.3, X0 + 301.7])
    y = np.array([Y0 + 45.1, Y0 + 222.2])
    expected = 80.0 + 0.05 * (x - X0) + 0.02 * (y - Y0)
    assert np.allclose(dem.sample(x, y), expected, atol=1e-3)
    assert np.isnan(dem.sample(np.array([X0 + 99999]), np.array([Y0])))[0]


def test_cli_build_survey_verify(repo: Path, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    assert main(["survey", "--region", "regions/test-dong"]) == 0
    survey = json.loads((repo / "registers" / "surveys" / "test-dong.json").read_text(encoding="utf-8"))
    assert any(i["source"] == "ngii-dem" for i in survey["items"])
    assert main(["build", "--region", "regions/test-dong", "--contours", "none"]) == 0
    status = json.loads((repo / "registers" / "production-status.json").read_text(encoding="utf-8"))
    assert status["regions"]["test-dong"]["status"] == "기본 제작"
    assert status["regions"]["test-dong"]["build"].startswith("b") and status["release"].startswith("r")
    assert main(["verify"]) == 0
    reports = list((repo / "registers" / "reports" / "test-dong").glob("*.md"))
    assert reports and "제작 결과 보고" in reports[0].read_text(encoding="utf-8")


def test_wfs_layer_in_3857_is_reprojected(repo: Path):
    """WFS로 받은 EPSG:3857 레이어(차도구간)도 지역 좌표로 맞게 들어온다."""
    from pyproj import Transformer

    vdir = repo / "data" / "raw" / "test-dong" / "vworld"
    tr = Transformer.from_crs("EPSG:5179", "EPSG:3857", always_xy=True)
    ring = [[X0 + 100, Y0 + 90], [X0 + 300, Y0 + 90], [X0 + 300, Y0 + 110], [X0 + 100, Y0 + 110], [X0 + 100, Y0 + 90]]
    xs, ys = tr.transform([p[0] for p in ring], [p[1] for p in ring])
    feat = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in zip(xs, ys)]]},
            "properties": {}}
    (vdir / "LT_C_A3DRIVEWAYSECTION.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [feat]}))
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"].append({"name": "LT_C_A3DRIVEWAYSECTION.geojson", "role": "carriageway",
                              "layer": "LT_C_A3DRIVEWAYSECTION", "crs": "EPSG:3857", "via": "wfs"})
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))

    from mytown_pipeline.sources import load_vworld

    data = load_vworld(repo / "data" / "raw" / "test-dong")
    poly = data.layers["carriageway"][0].geom
    assert abs(poly.bounds[0] - (X0 + 100)) < 0.01 and abs(poly.bounds[3] - (Y0 + 110)) < 0.01
    result = _build(repo)
    assert result.report["roads"]["carriagewayPolygons"] == 1


def test_repository_region_configs_load():
    """저장소의 실제 지역 설정이 모두 읽혀야 한다."""
    root = Path(__file__).resolve().parents[2]
    configs = sorted((root / "regions").glob("*/region.json"))
    assert configs
    for cfg in configs:
        region = load_region(cfg.parent)
        assert region.layers and all(layer.role for layer in region.layers)
