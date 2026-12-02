"""지표 피복 (ADR-0008): 합성 토지피복지도 SHP. 실제 지물이 아니며 배포물에 들어가지 않는다."""

from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pyproj import CRS, Transformer
import shapely

from mytown_pipeline.build import build_region
from mytown_pipeline.config import load_region
from mytown_pipeline.groundtex import COLORS, LANDCOVER_COLORS, render_ground
from mytown_pipeline.landcover import LandcoverSource

from .conftest import X0, Y0

TO_5186 = Transformer.from_crs("EPSG:5179", "EPSG:5186", always_xy=True)


def _ring_5186(coords, clockwise: bool):
    xs, ys = TO_5186.transform([c[0] for c in coords], [c[1] for c in coords])
    ring = list(zip(xs, ys))
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring[:-1], ring[1:]))
    if (area < 0) != clockwise:
        ring = ring[::-1]
    return ring


def _square(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]


def write_shp(base: Path, records: list[tuple[list[list], int]], field: str = "L3_CODE") -> None:
    """다각형 SHP/SHX/DBF/PRJ 쓰기. records: ([바깥 고리, 구멍 고리…] (EPSG:5179), 코드)."""
    contents = []
    for rings, _ in records:
        rr = [_ring_5186(r, clockwise=(k == 0)) for k, r in enumerate(rings)]
        pts = [p for r in rr for p in r]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        parts, n = [], 0
        for r in rr:
            parts.append(n)
            n += len(r)
        body = struct.pack("<i4d2i", 5, min(xs), min(ys), max(xs), max(ys), len(rr), len(pts))
        body += struct.pack(f"<{len(parts)}i", *parts) + struct.pack(f"<{2 * len(pts)}d", *[v for p in pts for v in p])
        contents.append(body)
    allx = [b for c in contents for b in struct.unpack_from("<4d", c, 4)]
    bbox = (min(allx[0::4]), min(allx[1::4]), max(allx[2::4]), max(allx[3::4]))

    def header(length_words):
        return struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length_words) + struct.pack("<2i4d4d", 1000, 5, *bbox, 0, 0, 0, 0)

    shp, shx, off = b"", b"", 50
    for k, c in enumerate(contents, start=1):
        shp += struct.pack(">2i", k, len(c) // 2) + c
        shx += struct.pack(">2i", off, len(c) // 2)
        off += 4 + len(c) // 2
    base.with_suffix(".shp").write_bytes(header(50 + len(shp) // 2) + shp)
    base.with_suffix(".shx").write_bytes(header(50 + len(shx) // 2) + shx)
    name = field.encode().ljust(11, b"\0")
    fdesc = name + b"N" + b"\0" * 4 + bytes([6, 0]) + b"\0" * 14
    hlen = 32 + 32 + 1
    rlen = 1 + 6
    dbf = struct.pack("<4BIHH20x", 3, 126, 12, 1, len(records), hlen, rlen) + fdesc + b"\r"
    dbf += b"".join(b" " + str(code).rjust(6).encode() for _, code in records) + b"\x1a"
    base.with_suffix(".dbf").write_bytes(dbf)
    base.with_suffix(".prj").write_text(CRS.from_epsg(5186).to_wkt("WKT1_ESRI"), encoding="ascii")


@pytest.fixture()
def landcover_dir(repo: Path) -> Path:
    d = repo / "data" / "raw" / "_shared" / "me-landcover"
    d.mkdir(parents=True)
    write_shp(d / "sheet_a", [
        ([_square(X0 - 50, Y0 + 150, 300, 200), _square(X0 + 50, Y0 + 200, 40, 40)], 321),  # 침엽수림 + 구멍
        ([_square(X0 + 250, Y0 - 50, 200, 200)], 411),  # 자연초지
        ([_square(X0 + 50, Y0 + 200, 40, 40)], 999),  # 표에 없는 코드
    ])
    return d


def test_reads_classes_holes_and_reprojects(landcover_dir: Path):
    lc = LandcoverSource(landcover_dir).read((X0 - 200, Y0 - 200, X0 + 800, Y0 + 800))
    assert lc.code_field == "L3_CODE"
    assert set(lc.classes) == {"forest_conifer", "grass_natural"}
    assert lc.unknown_codes == {999: 1}
    forest = lc.classes["forest_conifer"]
    assert forest.area == pytest.approx(300 * 200 - 40 * 40, rel=1e-3)  # 구멍이 빠졌다
    assert forest.contains(shapely.Point(X0, Y0 + 300))  # EPSG:5186 → 5179 로 제자리에
    assert not forest.contains(shapely.Point(X0 + 70, Y0 + 220))
    assert any(k.endswith("sheet_a.shp") for k in lc.file_hashes)


def test_ground_texture_uses_landcover_and_keeps_vworld_on_top():
    ext = (0.0, 0.0, 64.0, 64.0)
    forest = shapely.box(0, 0, 64, 64)
    fp = shapely.box(20, 20, 44, 44).difference(shapely.box(28, 28, 36, 36))  # 마당(구멍)이 있는 건물 바닥
    layers = {"landcover": {"forest_conifer": forest}, "footprints": fp}
    a = render_ground(ext, 64, layers, origin=(965000.0, 1932000.0))
    b = render_ground(ext, 64, layers, origin=(965000.0, 1932000.0))
    assert a == b  # AG-05
    img = np.asarray(Image.open(io.BytesIO(a)).convert("RGB")).astype(int)
    corner = img[2:10, 2:10].reshape(-1, 3)
    base = np.array(LANDCOVER_COLORS["forest_conifer"])
    assert np.abs(corner.mean(axis=0) - base).max() < 20
    assert corner.std(axis=0).max() > 0.5  # 질감 잡음이 있다
    assert np.abs(img[24, 24] - np.array(COLORS["footprint"])).max() <= 3
    courtyard = img[32, 32]  # 구멍은 아래의 숲 색이 그대로
    assert np.abs(courtyard - base).max() < 30


def test_noise_is_continuous_across_tiles():
    """같은 절대 좌표면 어느 타일에서 그려도 같은 색 (타일·동 경계에서 이어진다)."""
    origin = (965000.0, 1932000.0)
    layers = {"landcover": {"forest_mixed": shapely.box(-100, -100, 200, 200)}}
    left = np.asarray(Image.open(io.BytesIO(render_ground((0, 0, 64, 64), 64, layers, origin))))
    shifted = np.asarray(Image.open(io.BytesIO(render_ground((32, 0, 96, 64), 64, layers, origin))))
    assert np.abs(left[8:56, 40:56].astype(int) - shifted[8:56, 8:24].astype(int)).max() <= 2


def test_build_with_landcover_reports_and_credits(repo: Path, landcover_dir: Path):
    region = load_region(repo / "regions" / "test-dong")
    kw = dict(repo_root=repo, raw_root=repo / "data" / "raw", landcover=LandcoverSource(landcover_dir))
    a = build_region(region, out_root=repo / "out_a", **kw)
    b = build_region(region, out_root=repo / "out_b", **kw)
    assert a.build == b.build and a.files == b.files  # AG-05
    plain = build_region(region, out_root=repo / "out_c", repo_root=repo, raw_root=repo / "data" / "raw")
    assert plain.build != a.build  # 피복 원자료는 입력 해시에 들어간다
    lc = a.report["landcover"]
    assert lc["available"] and lc["codeField"] == "L3_CODE"
    assert lc["areaInRegionM2"]["forest_conifer"] > 0
    assert any(k.startswith("me-landcover/") for k in a.report["rawFiles"])
    assert any("토지피복지도" in e for e in a.report["estimates"])
    import json
    meta = json.loads((a.build_dir / "build.json").read_text(encoding="utf-8"))
    assert "me-landcover" in [s["id"] for s in meta["sources"]]
    assert plain.report["landcover"]["available"] is False


def _add_vworld_layers(repo: Path) -> None:
    import json

    from .conftest import fc, poly_feature, square

    vdir = repo / "data" / "raw" / "test-dong" / "vworld"
    files = {  # 속성 이름·값은 실제 성남시 자료(2026-12-02 받음)의 형식을 따른다
        "LT_C_FSDIFRSTS.geojson": ("forest", "LT_C_FSDIFRSTS", [
            poly_feature(square(X0 + 200, Y0 + 150, 200, 150), {"toyanghyun": "B₂", "name": "갈색약건산림토양"}),
            poly_feature(square(X0, Y0, 50, 50), {"toyanghyun": "R", "name": "제지"}),
            poly_feature(square(X0 + 60, Y0, 60, 50), {"toyanghyun": "C", "name": "경작지"}),
        ]),
        "LT_C_UPISUQ153.geojson": ("parks", "LT_C_UPISUQ153", [
            poly_feature(square(X0 + 150, Y0 + 150, 150, 150),
                         {"lcl_nam": "공원", "dgm_nm": "근린공원", "exc_nam": "집행완료"}),  # 일부가 숲과 겹친다
            poly_feature(square(X0 + 300, Y0, 100, 60), {"lcl_nam": "녹지", "dgm_nm": "완충녹지", "exc_nam": "부분집행"}),
            poly_feature(square(X0 + 60, Y0 + 220, 40, 40), {"lcl_nam": "공공공지", "exc_nam": "집행완료"}),
            poly_feature(square(X0 + 150, Y0 + 60, 40, 40), {"lcl_nam": "공원", "exc_nam": "미집행"}),
        ]),
        "LT_C_A5PARKINGLOT.geojson": ("parking", "LT_C_A5PARKINGLOT", [
            poly_feature(square(X0 + 220, Y0 + 160, 30, 20), {}),  # 숲 안 주차장
        ]),
    }
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8"))
    for name, (role, layer, feats) in files.items():
        (vdir / name).write_text(json.dumps(fc(feats), ensure_ascii=False), encoding="utf-8")
        manifest["files"].append({"name": name, "role": role, "layer": layer, "count": len(feats)})
    (vdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_vworld_layers_stand_in_without_landcover_map(repo: Path):
    from mytown_pipeline.landcover import landcover_from_vworld
    from mytown_pipeline.sources import load_vworld

    _add_vworld_layers(repo)
    vw = load_vworld(repo / "data" / "raw" / "test-dong")
    lc = landcover_from_vworld(vw.layers)
    assert set(lc.classes) == {"forest_mixed", "field", "grass_artificial", "grass_natural", "paved"}
    forest, park, parking = lc.classes["forest_mixed"], lc.classes["grass_artificial"], lc.classes["paved"]
    assert forest.area == pytest.approx(200 * 150 - 30 * 20, rel=1e-2)  # 제지는 칠하지 않고, 주차면이 뚫는다
    assert lc.classes["field"].area == pytest.approx(60 * 50, rel=1e-2)  # 경작지
    assert park.area == pytest.approx(150 * 150 - 100 * 150, rel=1e-2)  # 숲과 겹친 부분은 숲, 미집행 공원은 빠짐
    assert parking.area == pytest.approx(30 * 20, rel=1e-2)
    assert not forest.intersects(park.buffer(-0.5))
    rep = lc.report()
    assert rep["source"] == "vworld" and rep["nameFields"] == "lcl_nam,name"
    f = rep["features"]
    assert f["forest:제지"] == 1 and f["parks:미집행"] == 1 and f["parks:칠하지 않음"] == 1

    region = load_region(repo / "regions" / "test-dong")
    a = build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out_a")
    b = build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out_b")
    assert a.files == b.files  # AG-05
    r = a.report["landcover"]
    assert r["available"] and r["source"] == "vworld"
    assert r["areaInRegionM2"]["forest_mixed"] > 0
    assert any("브이월드 산림입지도" in e for e in a.report["estimates"])
