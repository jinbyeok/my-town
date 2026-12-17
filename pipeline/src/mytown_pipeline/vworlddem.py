"""브이월드 3차원 지형(DEM) 15레벨 타일 → 지형 표고 (ADR-0032).

원자료: data/raw/_shared/vworld-dem/15_<IDX>_<IDY>.bin (tools/fetch-vworld-dem.mjs). 경위도 36/2^15 도 타일마다
65×65 표고값(float32, 북쪽 행 먼저, 가장자리 값은 이웃 타일과 같다). 성남에서 약 1.5 × 1.9 m 간격, 정표고.

- 타일이 있는 곳은 타일 값을 쌍선형으로 읽는다.
- 타일이 없는 곳은 잠근 등고선 지형(contours.py, ADR-0018)을 쓴다. 15레벨이 없다고 확인한 칸(manifest 의 missing)은
  둘레 타일과의 높이 차를 FADE_M 안에서 0 으로 줄여 이어 턱이 생기지 않게 한다. 이 보정은 이어진 빈 칸 무리마다 따로
  풀므로 어느 동을 만들든 같은 값이다(ADR-0006).
- registers/dem-exclusions.json 의 칸은 타일을 받았어도 쓰지 않고 빈 칸으로 다룬다 (보안시설 구역, ADR-0032).
- 타일 묶음의 지문은 registers/dem-lock.json 에 잠근다. 다르면 제작을 멈춘다 — 다른 작업이 지형을 바꾸지 못하게.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
from pyproj import Transformer

from .crs import EPSG_5179

ALGORITHM = "vworld-dem15-v1"
SOURCE_ID = "vworld-3d-dem"
DEM_DIR = "data/raw/_shared/vworld-dem"
LOCK_FILE = "registers/dem-lock.json"
EXCLUSIONS_FILE = "registers/dem-exclusions.json"
LOCK_VERSION = 1
LEVEL = 15
TILE_DEG = 36 / 2**LEVEL
N = 65
FADE_M = 120.0  # 빈 칸 안쪽으로 둘레와의 높이 차를 줄여 가는 폭
FADE_CELL_M = 8.0  # 보정 격자 간격 = 지형 정점 간격
FADE_ITERS = 4000
RULE = "운영자 승인 없이 지형(DEM 타일)을 바꾸지 않습니다 (ADR-0018·0032)"


class DemLockError(RuntimeError):
    pass


def tile_name(i: int, j: int) -> str:
    return f"{LEVEL}_{i}_{j}.bin"


def tiles_digest(hashes: dict[str, str]) -> str:
    """타일 묶음의 지문 (tools/fetch-vworld-dem.mjs 의 tilesDigest 와 같은 규칙)."""
    h = hashlib.sha256()
    for name in sorted(hashes):
        h.update(f"{name}={hashes[name]}\n".encode())
    return h.hexdigest()


def load_exclusions(root: Path) -> frozenset[tuple[int, int]]:
    """타일이 있어도 쓰지 않을 칸 (IDX, IDY)."""
    p = root / EXCLUSIONS_FILE
    if not p.exists():
        return frozenset()
    areas = json.loads(p.read_text(encoding="utf-8"))["areas"]
    return frozenset(_cell(t) for a in areas for t in a["tiles"])


def _cell(t: str) -> tuple[int, int]:
    i, j = t.split("_")
    return int(i), int(j)


def lock_record(manifest: dict, excluded=frozenset()) -> dict:
    return {"version": LOCK_VERSION, "rule": RULE, "source": SOURCE_ID, "algorithm": ALGORITHM, "fadeM": FADE_M,
            "tiles": manifest["tiles"], "missing": len(manifest["missing"]), "digest": manifest["digest"],
            "excluded": hashlib.sha256(json.dumps(sorted(excluded)).encode()).hexdigest()}


def open_dem(root: Path, base, arg: str | None = None, verify: bool = False):
    """--dem 값으로 DEM 지형을 연다. 'none' 이거나 자료도 잠금도 없으면 등고선 지형(base) 그대로."""
    if arg == "none" or base is None:
        return base
    d, lock_path = root / DEM_DIR, root / LOCK_FILE
    if not (d / "manifest.json").exists():
        if lock_path.exists():
            raise DemLockError(f"지형이 DEM 타일로 잠겨 있는데({LOCK_FILE}) {DEM_DIR} 에 자료가 없습니다. {RULE}.")
        return base
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    excluded = load_exclusions(root)
    if lock_path.exists():
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        now = lock_record(manifest, excluded)
        diff = [k for k in ("version", "algorithm", "fadeM", "digest", "excluded") if lock.get(k) != now[k]]
        if diff:
            raise DemLockError(f"DEM 타일이나 잇는 방법이 잠금 기록({LOCK_FILE})과 다릅니다: {', '.join(diff)}. {RULE}.")
    if verify:
        found = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in d.glob(f"{LEVEL}_*.bin")}
        if tiles_digest(found) != manifest["digest"]:
            raise DemLockError(f"{DEM_DIR} 의 타일이 manifest.json 의 지문과 다릅니다. {RULE}.")
    return VWorldDem(d, manifest, base, excluded)


def _groups(cells: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """이어진(대각선 포함) 칸끼리 묶는다. 순서는 가장 작은 칸 순."""
    left, out = set(cells), []
    for c in sorted(cells):
        if c not in left:
            continue
        left.discard(c)
        stack, group = [c], []
        while stack:
            i, j = stack.pop()
            group.append((i, j))
            for q in ((i + a, j + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if q in left:
                    left.discard(q)
                    stack.append(q)
        out.append(sorted(group))
    return out


def _bilinear(g: np.ndarray, r, c, fr, fc) -> np.ndarray:
    return (g[r, c] * (1 - fc) + g[r, c + 1] * fc) * (1 - fr) + (g[r + 1, c] * (1 - fc) + g[r + 1, c + 1] * fc) * fr


class _Window:
    """타일 (i0..i1, j0..j1) 을 한 배열로. 없는 타일은 NaN."""

    def __init__(self, directory: Path, excluded, i0: int, j0: int, i1: int, j1: int):
        self.range = (i0, j0, i1, j1)
        self.z = np.full((j1 - j0 + 1, i1 - i0 + 1, N, N), np.nan, dtype=np.float32)
        self.hashes: dict[str, str] = {}
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                p = directory / tile_name(i, j)
                if (i, j) in excluded or not p.exists():
                    continue
                raw = p.read_bytes()
                self.z[j - j0, i - i0] = np.frombuffer(raw, "<f4").reshape(N, N)[::-1]  # 남쪽 행 먼저로
                self.hashes[p.name] = hashlib.sha256(raw).hexdigest()

    def covers(self, i0, j0, i1, j1) -> bool:
        a = self.range
        return a[0] <= i0 and a[1] <= j0 and a[2] >= i1 and a[3] >= j1

    def sample(self, u, v) -> np.ndarray:
        """u, v = 타일 단위 좌표 (정수부 타일 번호)."""
        i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
        fc, fr = (u - i) * (N - 1), (v - j) * (N - 1)
        c = np.minimum(fc.astype(np.int64), N - 2)
        r = np.minimum(fr.astype(np.int64), N - 2)
        fc, fr = fc - c, fr - r
        z, a, b = self.z, j - self.range[1], i - self.range[0]
        return ((z[a, b, r, c] * (1 - fc) + z[a, b, r, c + 1] * fc) * (1 - fr)
                + (z[a, b, r + 1, c] * (1 - fc) + z[a, b, r + 1, c + 1] * fc) * fr)


class VWorldDem:
    """등고선 지형(base) 위에 DEM 타일을 얹은 표고. ContourDem 과 같은 방법으로 쓴다."""

    def __init__(self, directory: Path, manifest: dict, base, excluded=frozenset()):
        self.directory, self.manifest, self.base, self.excluded = directory, manifest, base, excluded
        self._to_ll = Transformer.from_crs(EPSG_5179, "EPSG:4326", always_xy=True)
        self._to_5179 = Transformer.from_crs("EPSG:4326", EPSG_5179, always_xy=True)
        self.groups = _groups({_cell(t) for t in manifest["missing"]} | set(excluded))
        self._group_of = {c: k for k, g in enumerate(self.groups) for c in g}
        self._fades: dict[int, tuple[float, float, np.ndarray]] = {}
        self._win: _Window | None = None
        self.used = 0  # 이 동 범위의 타일 수

    # ContourDem 과 같은 바깥 모양 (build.py 가 쓰는 것)
    @property
    def lock(self):
        return self.base.lock

    @property
    def fallback(self):
        return self.base.fallback

    @fallback.setter
    def fallback(self, v):
        self.base.fallback = v

    @property
    def fallback_blocks(self):
        return self.base.fallback_blocks

    def reset_usage(self) -> None:
        self.base.reset_usage()
        self._win, self.used = None, 0

    def prepare(self, extent) -> str:
        return self.base.prepare(extent)

    def tiles_hash(self, extent) -> str | None:
        """extent(EPSG:5179) 에 쓰는 타일과 빈 칸 보정의 지문 (입력 해시용). 타일이 하나도 없으면 None."""
        e = np.linspace(0, 1, 33)
        x0, y0, x1, y1 = extent
        xs = np.concatenate([x0 + (x1 - x0) * e] * 2 + [np.full(33, x0), np.full(33, x1)])
        ys = np.concatenate([np.full(33, y0), np.full(33, y1)] + [y0 + (y1 - y0) * e] * 2)
        u, v = self._uv(xs, ys)
        rng = tuple(int(math.floor(f(a))) for f, a in ((np.min, u), (np.min, v), (np.max, u), (np.max, v)))
        self._win = _Window(self.directory, self.excluded, *rng)
        self.used = len(self._win.hashes)
        if not self.used:
            return None
        h = hashlib.sha256(f"{ALGORITHM};fade={FADE_M:g},{FADE_CELL_M:g},{FADE_ITERS}\n{tiles_digest(self._win.hashes)}\n".encode())
        i0, j0, i1, j1 = rng
        for k in sorted({g for (i, j), g in self._group_of.items() if i0 <= i <= i1 and j0 <= j <= j1}):
            ox, oy, d = self._fade(k)
            h.update(f"fade {self.groups[k][0]} {ox:.0f},{oy:.0f} {d.shape}\n".encode())
            h.update(d.astype("<f4").tobytes())
        return h.hexdigest()

    def _uv(self, x, y):
        lon, lat = self._to_ll.transform(x, y)
        return (np.asarray(lon) + 180) / TILE_DEG, (np.asarray(lat) + 90) / TILE_DEG

    def _fade(self, k: int):
        """빈 칸 무리 k 의 보정 격자 (왼쪽 아래 x, y, 값): 둘레 타일에서는 DEM − 등고선, 안쪽으로 FADE_M 에서 0."""
        if k in self._fades:
            return self._fades[k]
        cells = self.groups[k]
        i0, i1 = min(i for i, _ in cells) - 1, max(i for i, _ in cells) + 1
        j0, j1 = min(j for _, j in cells) - 1, max(j for _, j in cells) + 1
        lon = np.array([i0, i1 + 1, i0, i1 + 1]) * TILE_DEG - 180
        lat = np.array([j0, j0, j1 + 1, j1 + 1]) * TILE_DEG - 90
        px, py = self._to_5179.transform(lon, lat)
        c = FADE_CELL_M
        x0, y0 = math.floor(min(px) / c) * c, math.floor(min(py) / c) * c
        gx, gy = np.meshgrid(np.arange(x0, max(px) + c, c), np.arange(y0, max(py) + c, c))
        u, v = self._uv(gx, gy)
        win = _Window(self.directory, self.excluded, *(int(math.floor(a)) for a in (u.min(), v.min(), u.max(), v.max())))
        z = win.sample(u, v)
        have = np.isfinite(z)
        near = have.copy()
        for _ in range(int(FADE_M / c)):
            n = near.copy()
            n[1:] |= near[:-1]
            n[:-1] |= near[1:]
            n[:, 1:] |= near[:, :-1]
            n[:, :-1] |= near[:, 1:]
            near = n
        free = near & ~have
        free[[0, -1]] = False
        free[:, [0, -1]] = False
        rim = np.zeros_like(have)  # 풀 칸에 닿는 타일 칸만 등고선과 견준다
        rim[1:] |= free[:-1]
        rim[:-1] |= free[1:]
        rim[:, 1:] |= free[:, :-1]
        rim[:, :-1] |= free[:, 1:]
        rim &= have
        d = np.zeros(gx.shape)
        b = self.base.sample(gx[rim], gy[rim])
        d[rim] = np.where(np.isfinite(b), z[rim] - b, 0.0)
        r, q = np.nonzero(free)
        for _ in range(FADE_ITERS):
            d[r, q] = (d[r - 1, q] + d[r + 1, q] + d[r, q - 1] + d[r, q + 1]) / 4
        self._fades[k] = (x0, y0, d)
        return self._fades[k]

    def sample(self, x, y) -> np.ndarray:
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        shape = x.shape
        x, y = x.ravel(), y.ravel()
        if not x.size:
            return np.zeros(shape)
        u, v = self._uv(x, y)
        i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
        need = (int(i.min()), int(j.min()), int(i.max()), int(j.max()))
        if self._win is None or not self._win.covers(*need):
            a = self._win.range if self._win is not None else need
            self._win = _Window(self.directory, self.excluded, min(a[0], need[0]), min(a[1], need[1]), max(a[2], need[2]), max(a[3], need[3]))
        z = self._win.sample(u, v).astype(np.float64)
        miss = ~np.isfinite(z)
        if miss.any():
            z[miss] = self.base.sample(x[miss], y[miss])
            idx = np.nonzero(miss)[0]
            of = np.array([self._group_of.get(c, -1) for c in zip(i[idx].tolist(), j[idx].tolist())])
            for k in np.unique(of[of >= 0]):
                s = idx[of == k]
                x0, y0, d = self._fade(int(k))
                gc, gr = (x[s] - x0) / FADE_CELL_M, (y[s] - y0) / FADE_CELL_M
                c = np.clip(np.floor(gc).astype(np.int64), 0, d.shape[1] - 2)
                r = np.clip(np.floor(gr).astype(np.int64), 0, d.shape[0] - 2)
                z[s] += _bilinear(d, r, c, gr - r, gc - c)
        return z.reshape(shape)

    def describe(self) -> dict:
        out = self.base.describe()
        if self.used:
            out["method"] = (f"{ALGORITHM}: 브이월드 DEM {LEVEL}레벨 타일 (약 1.5 × 1.9 m) 쌍선형. 타일이 없는 곳은 "
                             f"등고선 지형에 둘레 높이 차를 {FADE_M:g} m 안에서 줄여 이음 — 등고선 지형: {out['method']}")
            out["vworldDem"] = {"source": SOURCE_ID, "algorithm": ALGORITHM, "level": LEVEL, "fadeM": FADE_M,
                                "tilesInExtent": self.used, "digest": self.manifest["digest"], "lock": LOCK_FILE}
        return out
