"""등고선 잠금 시험 (ADR-0018). 잠근 지형은 다른 입력이 바뀌어도 그대로여야 한다."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

from mytown_pipeline.cli import main
from mytown_pipeline.config import BuildParams
from mytown_pipeline.contourlock import (LOCK_FILE, STORE_DIR, ContourLock, ContourLockError, find_blocks,
                                         terrain_params, write_lock)
from mytown_pipeline.contours import ALGORITHM, ContourDem, ContourSource, GridParams

from .test_contours import CX, CY, cone_contours, write_contour_shp

REPO = Path(__file__).resolve().parents[2]
P = GridParams(block_m=1024, cell_m=4, margin_m=256, fine_iters=20)
P_CHANGED = replace(P, fine_iters=21)  # 보간 매개변수만 바뀐 입력 → 열쇠·격자가 달라진다
XS = np.linspace(CX, CX + 300, 31)  # 블록 하나(943, 1885)의 핵심 범위 안쪽
YS = np.full(XS.shape, CY - 400)


def _dem(tmp: Path, params: GridParams, cache: str, lock=None) -> ContourDem:
    return ContourDem(ContourSource(tmp / "src", tmp / "idx"), tmp / cache, params, lock=lock)


@pytest.fixture()
def locked(tmp_path: Path):
    (tmp_path / "src").mkdir()
    write_contour_shp(tmp_path / "src" / "N3L_F0010000_001.shp", cone_contours())
    dem = _dem(tmp_path, P, "dem")
    z0 = dem.sample(XS, YS)
    blocks = sorted(dem.used)
    root = tmp_path / "repo"
    write_lock(root, tmp_path / "dem", blocks, "rtest", ALGORITHM, P, BuildParams())
    return tmp_path, root, ContourLock(root / LOCK_FILE, root / STORE_DIR), z0, blocks


def test_locked_terrain_stays_when_inputs_change(locked):
    tmp, root, lock, z0, blocks = locked
    assert blocks == [(943, 1885)] and np.all(np.isfinite(z0))
    # 잠그지 않으면 같은 입력 변경으로 지형이 달라진다 (아래 확인이 뜻이 있다는 것)
    assert not np.array_equal(_dem(tmp, P_CHANGED, "free").sample(XS, YS), z0)

    dem = _dem(tmp, P_CHANGED, "dem2", lock=lock)
    assert np.array_equal(dem.sample(XS, YS), z0)
    lk = dem.describe()["contourLock"]
    assert lk == {"file": LOCK_FILE, "release": "rtest", "blocks": 1, "lockedBlocks": 1,
                  "inputsChanged": ["943,1885"], "unlockedBlocks": []}
    assert not list((tmp / "dem2").glob("*.npz"))  # 잠근 블록은 새로 풀지도, 캐시에 쓰지도 않는다

    # 같은 입력이면 '입력 바뀜' 없이 같은 지형
    same = _dem(tmp, P, "dem3", lock=lock)
    assert np.array_equal(same.sample(XS, YS), z0)
    assert same.describe()["contourLock"]["inputsChanged"] == []


def test_unlocked_blocks_are_built_and_reported(locked):
    tmp, _, lock, _, _ = locked
    dem = _dem(tmp, P, "dem4", lock=lock)
    far = CX + 50_000.0  # 등고선이 없는 곳 — 잠금에 없는 새 블록
    dem.sample(np.array([far]), np.array([CY - 400]))
    lk = dem.describe()["contourLock"]
    assert lk["lockedBlocks"] == 0 and lk["unlockedBlocks"]


def test_tampered_store_is_refused(locked):
    tmp, root, lock, _, blocks = locked
    (bx, by), = blocks
    p = root / STORE_DIR / f"b{bx}_{by}.npz"
    with np.load(p, allow_pickle=False) as z:
        parts = {k: z[k] for k in z.files}
    parts["grid"] = parts["grid"] + np.float32(1.0)
    np.savez_compressed(p, **parts)
    with pytest.raises(ContourLockError, match="잠금 기록과 다릅니다"):
        _dem(tmp, P, "dem5", lock=lock).sample(XS, YS)


def test_missing_store_rebuilds_only_from_same_inputs(locked):
    tmp, root, lock, z0, _ = locked
    shutil.rmtree(root / STORE_DIR)
    assert np.array_equal(_dem(tmp, P, "dem6", lock=lock).sample(XS, YS), z0)  # 같은 입력 → 다시 풀어 기록과 견줌
    with pytest.raises(ContourLockError, match="보관본이"):
        _dem(tmp, P_CHANGED, "dem7", lock=lock).sample(XS, YS)


def test_terrain_mesh_spacing_is_locked(locked):
    _, _, lock, _, _ = locked
    lock.check_terrain(BuildParams())
    with pytest.raises(ContourLockError, match="terrain_step_m"):
        lock.check_terrain(BuildParams(terrain_step_m=16.0))


def test_relock_needs_replace_and_blocks_are_found_by_report_hash(locked):
    tmp, root, _, _, blocks = locked
    with pytest.raises(ContourLockError, match="--replace"):
        write_lock(root, tmp / "dem", blocks, "rtest", ALGORITHM, P, BuildParams())
    keys = {(bx, by): f"k{bx}_{by}" for bx in range(10, 14) for by in range(20, 23)}
    h = hashlib.sha256()
    want = [(bx, by) for bx in (11, 12) for by in (20, 21, 22)]
    for bx, by in want:
        h.update(f"{bx},{by}={keys[(bx, by)]}\n".encode())
    assert find_blocks(keys, h.hexdigest()) == want
    assert find_blocks(keys, "0" * 64) is None


def test_cli_refuses_to_build_without_contours_when_locked(repo: Path, monkeypatch):
    lock = {"version": 1, "release": "rtest", "blocks": {}, "terrain": {}}
    (repo / "registers" / "contour-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit, match="등고선이 잠겨"):
        main(["build", "--region", "regions/test-dong", "--contours", "none", "--no-release"])


def test_repo_lock_matches_code():
    """저장소의 잠금이 지금 코드의 보간·매개변수와 같아야 한다. 다르면 운영자 승인 없이 등고선 코드를 바꾼 것이다."""
    p = REPO / LOCK_FILE
    if not p.exists():
        pytest.skip("등고선 잠금 없음")
    data = json.loads(p.read_text(encoding="utf-8"))
    msg = "등고선 잠금(ADR-0018): 운영자 승인 없이 등고선 보간·매개변수·지형 메시 간격을 바꾸지 마세요"
    assert data["algorithm"] == ALGORITHM, msg
    assert data["params"] == asdict(GridParams()), msg
    assert data["terrain"] == terrain_params(BuildParams()), msg
