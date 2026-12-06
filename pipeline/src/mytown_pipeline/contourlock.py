"""등고선(지형 표고) 잠금 (ADR-0018).

운영자 지시(2026-12-06): 지금 만든 등고선 지형은 다른 지도 작업으로 바뀌면 안 된다. 바꿀 때는 운영자에게 먼저 묻는다.

- 잠금 기록 `registers/contour-lock.json` (Git): 블록마다 열쇠(입력 지문)와 표고 격자 내용 해시, 지형 메시 간격.
- 보관본 `data/contour-lock/dem/b<bx>_<by>.npz` (Git 밖): 잠글 때 캐시에서 복사한 표고 블록.
- 제작할 때 잠근 블록은 다시 풀지 않고 보관본을 그대로 쓴다. 정밀도로지도가 늘거나 보간 매개변수가 바뀌어
  블록 입력이 달라져도 지형은 그대로이고, 보고서(dem.contourLock.inputsChanged)와 로그에 남긴다.
- 잠금에 없는 블록(새로 제작하는 지역)은 평소대로 만든다. 잠그려면 운영자 승인 뒤 `contour-lock` 명령.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict
from pathlib import Path

import numpy as np

LOCK_VERSION = 1
LOCK_FILE = "registers/contour-lock.json"
STORE_DIR = "data/contour-lock/dem"
# 지형 메시 간격 — 바꾸면 같은 표고로도 지형 모양이 달라지므로 함께 잠근다
TERRAIN_PARAMS = ("terrain_step_m", "root_terrain_step_m", "far_terrain_step_m", "mid_terrain_steps_m")
RULE = "운영자 승인 없이 등고선(지형 표고)을 바꾸지 않습니다 (ADR-0018)"


class ContourLockError(RuntimeError):
    pass


def grid_hash(grid: np.ndarray) -> str:
    """표고 격자 내용 해시 (모양 + float32 little-endian 바이트)."""
    g = np.ascontiguousarray(grid, dtype="<f4")
    h = hashlib.sha256(json.dumps(list(g.shape)).encode())
    h.update(g.tobytes())
    return h.hexdigest()


def terrain_params(params) -> dict:
    out = {}
    for name in TERRAIN_PARAMS:
        v = getattr(params, name)
        out[name] = [float(x) for x in v] if isinstance(v, (tuple, list)) else float(v)
    return out


def block_name(bx: int, by: int) -> str:
    return f"{bx},{by}"


class ContourLock:
    def __init__(self, path: Path, store: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != LOCK_VERSION:
            raise ContourLockError(f"{path}: 등고선 잠금 판 {data.get('version')} 을 읽지 못합니다 (기대: {LOCK_VERSION})")
        self.path = path
        self.store = store
        self.data = data
        self.blocks: dict[tuple[int, int], dict] = {
            tuple(int(v) for v in k.split(",")): e for k, e in data["blocks"].items()}
        self.terrain: dict = data.get("terrain", {})

    @classmethod
    def from_repo(cls, root: Path, arg: str | None):
        """--contour-lock 값으로 잠금을 연다. 'none' 이면 None, 파일이 없으면 None."""
        if arg == "none":
            return None
        p = root / (arg or LOCK_FILE)
        if not p.exists():
            if arg:
                raise SystemExit(f"등고선 잠금 파일이 없습니다: {arg}")
            return None
        return cls(p, root / STORE_DIR)

    def describe(self) -> dict:
        return {"file": LOCK_FILE, "release": self.data.get("release"), "blocks": len(self.blocks)}

    def check_terrain(self, params) -> None:
        """지형 메시 간격이 잠근 값과 다르면 멈춘다."""
        now = terrain_params(params)
        diff = {k: (self.terrain.get(k), v) for k, v in now.items() if k in self.terrain and self.terrain[k] != v}
        if diff:
            detail = ", ".join(f"{k}: 잠금 {a} → 지금 {b}" for k, (a, b) in sorted(diff.items()))
            raise ContourLockError(f"지형 메시 간격이 잠근 값과 다릅니다 ({detail}). {RULE}. "
                                   "운영자가 승인했다면 --contour-lock none 으로 제작한 뒤 contour-lock 으로 다시 잠급니다.")

    def load(self, bx: int, by: int):
        """잠근 블록 보관본 (key, grid|None, points, road_points). 없거나 기록과 다르면 None."""
        e = self.blocks[(bx, by)]
        p = self.store / f"b{bx}_{by}.npz"
        if not p.exists():
            return None
        with np.load(p, allow_pickle=False) as z:
            key, grid = str(z["key"]), z["grid"]
            points, road_points = int(z["points"]), int(z["road_points"])
        if key != e["key"] or grid_hash(grid) != e["grid"]:
            raise ContourLockError(f"잠근 등고선 블록 {bx},{by} 보관본({p})이 잠금 기록과 다릅니다. {RULE}.")
        return key, (grid if grid.size else None), points, road_points

    def require_inputs(self, bx: int, by: int, key: str) -> None:
        """보관본이 없을 때: 입력이 잠글 때와 같아야 같은 지형을 다시 풀 수 있다."""
        if key != self.blocks[(bx, by)]["key"]:
            raise ContourLockError(
                f"잠근 등고선 블록 {bx},{by} 의 보관본이 {self.store} 에 없고, 입력이 바뀌어 같은 지형을 다시 만들 수 없습니다. "
                f"보관본을 되살리거나(객체 저장소) 운영자에게 물어 주세요. {RULE}.")

    def verify(self, bx: int, by: int, grid) -> None:
        """보관본 없이 다시 풀거나 캐시에서 읽은 블록이 잠금 기록과 같은지 본다."""
        g = grid if grid is not None else np.empty(0, np.float32)
        if grid_hash(g) != self.blocks[(bx, by)]["grid"]:
            raise ContourLockError(f"다시 만든 등고선 블록 {bx},{by} 이 잠근 지형과 다릅니다. {RULE}.")


# ── 잠그기 (운영자 승인 뒤에만) ─────────────────────────────


def _blocks_hash(keys: dict, blocks) -> str:
    h = hashlib.sha256()
    for bx, by in blocks:
        h.update(f"{bx},{by}={keys[(bx, by)]}\n".encode())
    return h.hexdigest()


def find_blocks(keys: dict[tuple[int, int], str], target: str) -> list[tuple[int, int]] | None:
    """동 보고서의 입력 해시(rawFiles['ngii-contour/blocks'])와 같은 블록 범위를 캐시 열쇠에서 찾는다.

    동이 쓰는 블록은 직사각형 범위(ContourDem.blocks_for, x 바깥·y 안쪽 순서)이므로 범위마다 해시를 견준다.
    해시가 같으면 블록 목록과 열쇠가 모두 같다.
    """
    xs = sorted({k[0] for k in keys})
    ys = sorted({k[1] for k in keys})
    for x0 in xs:
        for x1 in (x for x in xs if x >= x0):
            for y0 in ys:
                for y1 in (y for y in ys if y >= y0):
                    blks = [(bx, by) for bx in range(x0, x1 + 1) for by in range(y0, y1 + 1)]
                    if all(b in keys for b in blks) and _blocks_hash(keys, blks) == target:
                        return blks
    return None


def release_blocks(root: Path, cache_dem: Path) -> tuple[list[tuple[int, int]], dict, list[str]]:
    """제작 상태(registers/production-status.json)의 동 빌드들이 쓴 블록. (블록, 캐시 열쇠, 등고선을 안 쓴 동)."""
    status = json.loads((root / "registers" / "production-status.json").read_text(encoding="utf-8"))
    keys = {}
    for p in sorted(cache_dem.glob("b*_*.npz")):
        bx, by = (int(v) for v in p.stem[1:].split("_"))
        with np.load(p, allow_pickle=False) as z:
            keys[(bx, by)] = str(z["key"])
    used: set[tuple[int, int]] = set()
    missing, no_contour = [], []
    for rid, info in sorted(status.get("regions", {}).items()):
        b = info.get("build")
        rp = root / "registers" / "reports" / rid / f"{b}.json"
        if not b or not rp.exists():
            missing.append(f"{rid}: 제작 결과 보고 없음")
            continue
        target = json.loads(rp.read_text(encoding="utf-8")).get("rawFiles", {}).get("ngii-contour/blocks")
        if target is None:
            no_contour.append(rid)
            continue
        blks = find_blocks(keys, target)
        if blks is None:
            missing.append(f"{rid}({b}): 캐시({cache_dem})에 이 빌드가 쓴 표고 블록이 없습니다")
            continue
        used.update(blks)
    if missing:
        raise ContourLockError("제작 상태의 등고선을 모두 확인하지 못해 잠그지 않았습니다:\n  " + "\n  ".join(missing))
    return sorted(used), keys, no_contour


def write_lock(root: Path, cache_dem: Path, blocks, release: str | None, algorithm: str, grid_params, build_params,
               replace: bool = False) -> dict:
    lock_path = root / LOCK_FILE
    store = root / STORE_DIR
    if lock_path.exists() and not replace:
        raise ContourLockError(f"{LOCK_FILE} 가 이미 있습니다. 잠근 등고선을 바꾸는 일이므로 운영자 승인 뒤 --replace 로만 다시 잠급니다.")
    entries = {}
    store.mkdir(parents=True, exist_ok=True)
    for bx, by in blocks:
        src = cache_dem / f"b{bx}_{by}.npz"
        with np.load(src, allow_pickle=False) as z:
            entries[block_name(bx, by)] = {"key": str(z["key"]), "grid": grid_hash(z["grid"]),
                                           "points": int(z["points"]), "roadPoints": int(z["road_points"])}
        shutil.copyfile(src, store / src.name)
    keep = {f"b{bx}_{by}.npz" for bx, by in blocks}
    for p in store.glob("b*_*.npz"):  # 잠금에서 빠진 블록의 보관본은 지운다 (--replace 일 때만 생긴다)
        if p.name not in keep:
            p.unlink()
    data = {
        "version": LOCK_VERSION,
        "rule": RULE + ". 수정이 필요하면 먼저 운영자에게 묻고, 승인받은 뒤에만 --replace 로 다시 잠급니다.",
        "release": release,
        "algorithm": algorithm,
        "params": asdict(grid_params),
        "terrain": terrain_params(build_params),
        "store": STORE_DIR,
        "blocks": dict(sorted(entries.items(), key=lambda kv: tuple(int(v) for v in kv[0].split(",")))),
    }
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return data
