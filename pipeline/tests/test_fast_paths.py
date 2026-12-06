"""빠르게 바꾼 계산이 이전 계산과 비트 단위로 같고, 동을 나눠 동시에 만들어도 산출물이 같다 (AG-05)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from mytown_pipeline.cli import main
from mytown_pipeline.contours import ContourDem, ContourSource, _relax
from mytown_pipeline.groundtex import noise_grid, value_noise

from .test_contours import CX, CY, cone_contours, write_contour_shp


def _bits(a: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(a).view(np.int64)


def test_noise_grid_matches_per_pixel_noise():
    rng = np.random.default_rng(1)
    for x0, y0, step, cell in ((965123.25, 1932456.75, 0.25, 8.0), (-37.1, -5.3, 0.5, 32.0), (0.0, 0.0, 3.0, 8.0)):
        cols = x0 + (np.arange(300) + 0.5) * step
        rows = y0 - (np.arange(257) + 0.5) * step  # 화면처럼 위에서 아래로
        expected = value_noise(*np.meshgrid(cols, rows), cell)
        assert np.array_equal(_bits(noise_grid(cols, rows, cell)), _bits(expected))
    cols = np.sort(rng.uniform(-1000, 1000, 50))
    assert np.array_equal(_bits(noise_grid(cols, cols[::-1], 8.0)), _bits(value_noise(*np.meshgrid(cols, cols[::-1]), 8.0)))


def _relax_reference(z, fixed, iters, omega):
    """바꾸기 전 구현 (격자 전체를 넓혀 계산) — 비교 기준."""
    ii, jj = np.indices(z.shape)
    free = ~fixed
    masks = [((ii + jj) % 2 == k) & free for k in (0, 1)]
    for _ in range(iters):
        for m in masks:
            p = np.pad(z, 1, mode="edge")
            avg = 0.25 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
            z[m] += omega * (avg[m] - z[m])


def test_relax_matches_reference_bit_for_bit():
    rng = np.random.default_rng(2)
    for shape in ((97, 97), (40, 63)):
        z0 = rng.normal(100, 10, shape)
        fixed = rng.random(shape) < 0.07
        fixed[0, :3] = True  # 가장자리 고정점
        a, b = z0.copy(), z0.copy()
        _relax_reference(a, fixed, 25, 1.85)
        _relax(b, fixed, 25, 1.85)
        assert np.array_equal(_bits(a), _bits(b))
        assert np.array_equal(b[fixed], z0[fixed])


def test_contour_usage_starts_fresh_for_each_region(tmp_path: Path):
    (tmp_path / "src").mkdir()
    write_contour_shp(tmp_path / "src" / "N3L_F0010000_001.shp", cone_contours())
    dem = ContourDem(ContourSource(tmp_path / "src", tmp_path / "idx"), tmp_path / "dem")
    far = CX + 200_000.0  # 등고선이 없는 곳 — 블록을 풀지 않고 '부족'으로 끝난다
    dem.sample(np.array([far, far + 5000.0]), np.array([CY, CY]))
    assert dem.describe()["blocks"] > 0
    dem.reset_usage()
    assert dem.describe()["blocks"] == 0 and not dem.fallback_blocks


def _builds(repo: Path, out: str) -> dict[str, bytes]:
    return {p.parent.parent.name: p.read_bytes() for p in (repo / out / "regions").glob("*/b*/build.json")}


def test_parallel_build_writes_the_same_bytes(repo: Path, neighbor: Path, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    common = ["build", "--all", "--contours", "none", "--no-release"]
    assert main([*common, "--jobs", "1", "--out", "out_seq"]) == 0
    assert main([*common, "--jobs", "2", "--out", "out_par"]) == 0
    log = capsys.readouterr().out
    assert "작업 프로세스 2개" in log and "[2/2]" in log
    seq, par = _builds(repo, "out_seq"), _builds(repo, "out_par")
    assert sorted(seq) == ["neighbor-dong", "test-dong"] and seq == par  # 보고서·파일 해시까지 같다
    for rid, data in par.items():
        meta = json.loads(data)
        for name, digest in meta["outputs"].items():
            assert (repo / "out_par" / "regions" / rid / meta["build"] / name).read_bytes() == \
                   (repo / "out_seq" / "regions" / rid / meta["build"] / name).read_bytes()
    status = json.loads((repo / "registers" / "production-status.json").read_text(encoding="utf-8"))
    assert set(status["regions"]) == {"neighbor-dong", "test-dong"}
