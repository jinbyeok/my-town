"""등고선 → 표고 격자 시험. 합성 등고선(원뿔 모양 언덕)으로 확인한다."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from mytown_pipeline.contours import ContourDem, ContourSource, GridParams, build_file_index

CX, CY = 966000.0, 1931000.0  # EPSG:5179, 블록 경계(2048 m 배수) 근처
PEAK, SLOPE = 300.0, 0.1  # 꼭대기 300 m, 10 m 갈 때 1 m 내려감


def write_contour_shp(path: Path, lines: list[tuple[np.ndarray, float, str]]) -> None:
    """최소 PolyLine SHP/SHX/DBF 작성기 (시험 전용)."""
    recs = []
    for i, (pts, _, _) in enumerate(lines):
        bb = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())
        content = struct.pack("<i4d2i", 3, *bb, 1, len(pts)) + struct.pack("<i", 0) + pts.astype("<f8").tobytes()
        recs.append(struct.pack(">2i", i + 1, len(content) // 2) + content)
    allpts = np.vstack([p for p, _, _ in lines])
    bb = (allpts[:, 0].min(), allpts[:, 1].min(), allpts[:, 0].max(), allpts[:, 1].max())

    def header(length_bytes):
        return struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length_bytes // 2) + struct.pack("<2i", 1000, 3) + \
            struct.pack("<8d", *bb, 0, 0, 0, 0)

    body = b"".join(recs)
    path.write_bytes(header(100 + len(body)) + body)
    shx = b""
    off = 100
    for r in recs:
        shx += struct.pack(">2i", off // 2, (len(r) - 8) // 2)
        off += len(r)
    path.with_suffix(".shx").write_bytes(header(100 + len(shx)) + shx)

    fields = [(b"UFID", b"C", 34, 0), (b"DIVI", b"C", 6, 0), (b"CONT", b"F", 19, 11)]
    rlen = 1 + sum(f[2] for f in fields)
    hlen = 32 + 32 * len(fields) + 1
    dbf = struct.pack("<4BIHH20x", 3, 126, 1, 1, len(lines), hlen, rlen)
    for name, typ, size, dec in fields:
        dbf += name.ljust(11, b"\0") + typ + b"\0" * 4 + bytes([size, dec]) + b"\0" * 14
    dbf += b"\r"
    for i, (_, z, divi) in enumerate(lines):
        dbf += b" " + f"U{i}".ljust(34).encode() + divi.ljust(6).encode() + f"{z:19.11e}".encode()
    dbf += b"\x1a"
    path.with_suffix(".dbf").write_bytes(dbf)


def cone_contours(interval=5.0):
    lines = []
    for z in np.arange(PEAK - interval, 0, -interval):
        r = (PEAK - z) / SLOPE
        t = np.linspace(0, 2 * np.pi, max(16, int(r / 5)))
        pts = np.column_stack([CX + r * np.cos(t), CY + r * np.sin(t)])
        lines.append((pts, float(z), "CTD002"))
    return lines


def test_index_reads_bbox_and_attributes(tmp_path: Path):
    shp = tmp_path / "src" / "N3L_F0010000_001.shp"
    shp.parent.mkdir()
    lines = cone_contours()
    write_contour_shp(shp, lines)
    fi = build_file_index(shp, chunk_bytes=4096)  # 작은 조각으로 읽어도 같아야 한다
    assert fi.bbox.shape == (len(lines), 4)
    assert np.allclose(fi.cont, [z for _, z, _ in lines])
    assert (fi.divi == 2).all()
    p0 = lines[0][0]
    assert np.allclose(fi.bbox[0], [p0[:, 0].min(), p0[:, 1].min(), p0[:, 0].max(), p0[:, 1].max()])


def test_cone_is_recovered_and_blocks_blend(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    write_contour_shp(src / "N3L_F0010000_001.shp", cone_contours())
    P = GridParams(block_m=1024, cell_m=4, margin_m=256, fine_iters=40)
    dem = ContourDem(ContourSource(src, tmp_path / "cache" / "idx"), tmp_path / "cache" / "dem", P)

    # 등고선 사이(언덕 중턱)는 원뿔 표고와 1 m 안쪽으로 맞아야 한다
    ang = np.linspace(0, 2 * np.pi, 50, endpoint=False)
    for r in (300.0, 1100.0, 2200.0):
        z = dem.sample(CX + r * np.cos(ang), CY + r * np.sin(ang))
        assert np.nanmax(np.abs(z - (PEAK - SLOPE * r))) < 1.0, r
    # 꼭대기는 가장 높은 등고선 높이로 평평해진다(표고점 없음)
    assert abs(float(dem.sample(np.array([CX]), np.array([CY]))[0]) - (PEAK - 5)) < 0.5

    # 블록 경계를 가로질러 연속이어야 한다 (1 m 간격 표본의 차이가 경사보다 크게 튀지 않음)
    bx = np.ceil((CX + 500) / P.block_m) * P.block_m
    xs = np.arange(bx - 300, bx + 300, 1.0)
    z = dem.sample(xs, np.full(xs.shape, CY + 300))
    assert np.all(np.isfinite(z))
    assert np.max(np.abs(np.diff(z))) < 0.3

    # 같은 입력이면 같은 값 (캐시를 읽어도 같다)
    dem2 = ContourDem(ContourSource(src, tmp_path / "cache" / "idx"), tmp_path / "cache" / "dem", P)
    assert np.array_equal(dem.sample(xs, xs * 0 + CY), dem2.sample(xs, xs * 0 + CY))
    ext = (CX - 500, CY - 500, CX + 500, CY + 500)
    assert dem.prepare(ext) == dem2.prepare(ext)
