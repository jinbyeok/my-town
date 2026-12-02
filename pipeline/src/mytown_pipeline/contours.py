"""등고선 → 수치표고 격자 (DT-01-1).

원자료: 국토지리정보원 전국 연속수치지형도 등고선 N3L_F0010000 (1/5,000, EPSG:5179, 공공누리 제1유형).
  필드: CONT(등고수치, m), DIVI(CTD001 계곡선 · CTD002 주곡선 · CTD003 간곡선 · CTD000 미분류).

- 전국 SHP는 시도와 무관하게 10만 건씩 나뉘어 있다. 파일마다 레코드 범위 색인을 한 번 만들어
  data/cache/contour/ 에 둔다. 이후에는 필요한 레코드만 골라 읽는다.
- 표고 격자는 EPSG:5179 절대 좌표에 맞춘 고정 블록(2,048 m)마다 만든다. 블록마다 둘레 512 m를
  더 넓혀 풀고, 표본을 뽑을 때 이웃 블록과 선형으로 섞는다. 같은 위치는 어느 동을 제작하든 같은
  값이 나오므로 이웃한 동의 지형이 틈 없이 맞물린다.
- 보간: 등고선이 지나는 격자점은 고정하고 나머지는 라플라스 방정식(조화 보간)으로 채운다.
  성긴 격자에서 푼 값을 올려 가며 다시 푼다(다중 격자). 가장 높은 등고선 안쪽(산꼭대기)과
  가장 낮은 등고선 안쪽(골짜기 바닥)은 그 등고선 높이로 평평해진다 — 표고점을 쓰지 않은 추정이다.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

SHP_GLOB = "N3L_F0010000_*.shp"
ALGORITHM = "contour-laplace-v1"
INDEX_VERSION = 1


@dataclass(frozen=True)
class GridParams:
    block_m: int = 2048  # 블록 한 변
    cell_m: int = 4  # 격자 간격 (지형 정점 8 m 의 약수: 정점이 격자점과 겹친다)
    margin_m: int = 512  # 블록 둘레로 더 넓혀 푸는 폭 = 이웃 블록과 섞는 폭의 절반
    densify_m: float = 2.0  # 등고선을 이 간격으로 촘촘히 찍어 격자에 새긴다
    coarse_levels: int = 5  # 2배씩 성긴 격자 단계 수
    fine_iters: int = 60  # 가장 촘촘한 격자에서 반복 횟수 (단계마다 2배)
    omega: float = 1.85  # SOR 이완 계수
    min_points: int = 50  # 블록 둘레 안 등고선 점이 이보다 적으면 보조 DEM을 쓴다


# ── 원자료 색인 ─────────────────────────────────────────────


def _read_shx(path: Path) -> tuple[np.ndarray, np.ndarray]:
    raw = np.fromfile(path, dtype=">i4", offset=100).reshape(-1, 2).astype(np.int64)
    return raw[:, 0] * 2, raw[:, 1] * 2 + 8  # 레코드 시작 바이트, 레코드 전체 길이(머리 8바이트 포함)


def _read_dbf_columns(path: Path, names: tuple[str, ...]) -> dict[str, np.ndarray]:
    with open(path, "rb") as f:
        head = f.read(32)
        nrec, hlen, rlen = struct.unpack_from("<IHH", head, 4)
        fields_raw = f.read(hlen - 32)
        f.seek(hlen)
        body = np.frombuffer(f.read(nrec * rlen), dtype=np.uint8).reshape(nrec, rlen)
    pos = 1  # 삭제 표시 1바이트
    layout = {}
    for i in range(0, len(fields_raw) - 1, 32):
        if fields_raw[i] == 0x0D:
            break
        name = fields_raw[i:i + 11].split(b"\0")[0].decode("ascii").upper()
        size = fields_raw[i + 16]
        layout[name] = (pos, size)
        pos += size
    out = {}
    for name in names:
        start, size = layout[name]
        out[name] = np.ascontiguousarray(body[:, start:start + size]).view(f"S{size}").ravel()
    return out


def _parse_float(col: np.ndarray) -> np.ndarray:
    vals = np.full(col.shape, np.nan)
    stripped = np.char.strip(col)
    ok = stripped != b""
    vals[ok] = stripped[ok].astype(np.float64)
    return vals


@dataclass
class _FileIndex:
    path: Path
    offsets: np.ndarray
    lengths: np.ndarray
    bbox: np.ndarray  # (N, 4) minx, miny, maxx, maxy
    cont: np.ndarray
    divi: np.ndarray  # 정수 코드 (CTD00x → x, 그 밖 -1)


def build_file_index(shp: Path, chunk_bytes: int = 256 << 20) -> _FileIndex:
    offsets, lengths = _read_shx(shp.with_suffix(".shx"))
    n = offsets.size
    bbox = np.full((n, 4), np.nan)
    ends = offsets + lengths
    with open(shp, "rb") as f:
        i = 0
        while i < n:
            start = offsets[i]
            j = int(np.searchsorted(ends, start + chunk_bytes, side="right"))
            j = max(j, i + 1)
            f.seek(int(start))
            buf = np.frombuffer(f.read(int(ends[j - 1] - start)), dtype=np.uint8)
            rel = offsets[i:j] - start + 8
            stype = buf[rel[:, None] + np.arange(4)].copy().view("<i4").ravel()
            box = buf[(rel + 4)[:, None] + np.arange(32)].copy().view("<f8").reshape(-1, 4)
            box[stype == 0] = np.nan  # 빈 도형
            bbox[i:j] = box
            i = j
    cols = _read_dbf_columns(shp.with_suffix(".dbf"), ("CONT", "DIVI"))
    cont = _parse_float(cols["CONT"])
    divi_s = np.char.strip(cols["DIVI"])
    divi = np.full(n, -1, dtype=np.int8)
    for k in range(5):
        divi[divi_s == f"CTD00{k}".encode()] = k
    if cont.size != n:
        raise ValueError(f"{shp.name}: SHP 레코드 {n}건과 DBF 레코드 {cont.size}건이 다릅니다")
    return _FileIndex(shp, offsets, lengths, bbox, cont, divi)


class ContourSource:
    """전국 등고선 SHP 묶음. 색인은 cache_dir 에 파일별로 저장한다."""

    def __init__(self, root: Path, cache_dir: Path):
        found: dict[str, Path] = {}
        for p in sorted(root.rglob(SHP_GLOB)):
            found.setdefault(p.name, p)  # 같은 이름이 여러 곳에 있으면 처음 것
        if not found:
            raise FileNotFoundError(f"{root} 아래에 {SHP_GLOB} 파일이 없습니다.")
        self.root = root
        self.paths = [found[k] for k in sorted(found)]
        self.cache_dir = cache_dir
        self._index: dict[int, _FileIndex] = {}

    def _cache_path(self, shp: Path) -> Path:
        return self.cache_dir / f"{shp.stem}.idx.npz"

    def index(self, i: int, log=None) -> _FileIndex:
        if i in self._index:
            return self._index[i]
        shp = self.paths[i]
        st = shp.stat()
        meta = {"v": INDEX_VERSION, "name": shp.name, "size": st.st_size, "mtime": st.st_mtime_ns}
        cp = self._cache_path(shp)
        if cp.exists():
            with np.load(cp, allow_pickle=False) as z:
                if json.loads(str(z["meta"])) == meta:
                    fi = _FileIndex(shp, z["offsets"], z["lengths"], z["bbox"], z["cont"], z["divi"])
                    self._index[i] = fi
                    return fi
        if log:
            log(f"등고선 색인 만들기: {shp.name} ({st.st_size / 1e9:.1f} GB)")
        fi = build_file_index(shp)
        cp.parent.mkdir(parents=True, exist_ok=True)
        tmp = cp.with_name(cp.stem + ".tmp.npz")
        np.savez(tmp, meta=json.dumps(meta), offsets=fi.offsets, lengths=fi.lengths, bbox=fi.bbox,
                 cont=fi.cont, divi=fi.divi)
        os.replace(tmp, cp)
        self._index[i] = fi
        return fi

    def ensure_index(self, log=None) -> None:
        for i in range(len(self.paths)):
            self.index(i, log)

    def select(self, bbox) -> list[tuple[int, np.ndarray]]:
        x0, y0, x1, y1 = bbox
        out = []
        for i in range(len(self.paths)):
            fi = self.index(i)
            b = fi.bbox
            hit = (b[:, 0] <= x1) & (b[:, 2] >= x0) & (b[:, 1] <= y1) & (b[:, 3] >= y0) & np.isfinite(fi.cont)
            hit &= fi.cont > -100
            recs = np.nonzero(hit)[0]
            if recs.size:
                out.append((i, recs))
        return out

    def fingerprint(self, selection) -> str:
        """고른 레코드의 내용 지문(이름·위치·길이·범위·등고수치). 파일 시각과 무관하다."""
        h = hashlib.sha256()
        for i, recs in selection:
            fi = self.index(i)
            h.update(fi.path.name.encode())
            h.update(recs.astype("<i8").tobytes())
            h.update(fi.offsets[recs].astype("<i8").tobytes())
            h.update(fi.lengths[recs].astype("<i8").tobytes())
            h.update(np.round(fi.bbox[recs], 3).astype("<f8").tobytes())
            h.update(np.round(fi.cont[recs], 3).astype("<f8").tobytes())
        return h.hexdigest()

    def read_points(self, selection, bbox, step: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """고른 등고선을 step 간격으로 촘촘히 찍은 점 (x, y, z). bbox 밖 점은 버린다."""
        xs, ys, zs = [], [], []
        x0, y0, x1, y1 = bbox
        for i, recs in selection:
            fi = self.index(i)
            with open(fi.path, "rb") as f:
                for r in recs:
                    f.seek(int(fi.offsets[r]) + 8)
                    content = f.read(int(fi.lengths[r]) - 8)
                    stype, = struct.unpack_from("<i", content, 0)
                    if stype not in (3, 13, 23):
                        continue
                    nparts, npts = struct.unpack_from("<ii", content, 36)
                    parts = np.frombuffer(content, "<i4", nparts, 44)
                    pts = np.frombuffer(content, "<f8", 2 * npts, 44 + 4 * nparts).reshape(-1, 2)
                    bounds = list(parts) + [npts]
                    for a, b in zip(bounds[:-1], bounds[1:]):
                        p = _densify(pts[a:b], step)
                        keep = (p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)
                        if keep.any():
                            xs.append(p[keep, 0])
                            ys.append(p[keep, 1])
                            zs.append(np.full(int(keep.sum()), fi.cont[r]))
        if not xs:
            e = np.empty(0)
            return e, e, e
        return np.concatenate(xs), np.concatenate(ys), np.concatenate(zs)


def _densify(p: np.ndarray, step: float) -> np.ndarray:
    if len(p) < 2:
        return p
    d = p[1:] - p[:-1]
    seg_len = np.hypot(d[:, 0], d[:, 1])
    ns = np.maximum(1, np.ceil(seg_len / step).astype(np.int64))
    seg = np.repeat(np.arange(len(d)), ns)
    j = np.arange(int(ns.sum())) - np.repeat(np.cumsum(ns) - ns, ns)
    frac = (j / ns[seg])[:, None]
    out = p[:-1][seg] + d[seg] * frac
    return np.vstack([out, p[-1:]])


# ── 블록 보간 ───────────────────────────────────────────────


def _relax(z: np.ndarray, fixed: np.ndarray, iters: int, omega: float) -> None:
    """적-흑 SOR. 고정점은 건드리지 않고, 바깥 경계는 기울기 0(반사)."""
    ii, jj = np.indices(z.shape)
    free = ~fixed
    masks = [((ii + jj) % 2 == k) & free for k in (0, 1)]
    for _ in range(iters):
        for m in masks:
            p = np.pad(z, 1, mode="edge")
            avg = 0.25 * (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:])
            z[m] += omega * (avg[m] - z[m])


def _rasterize(x, y, z, x0, y0, cell, n) -> tuple[np.ndarray, np.ndarray]:
    ci = np.rint((x - x0) / cell).astype(np.int64)
    ri = np.rint((y - y0) / cell).astype(np.int64)
    ok = (ci >= 0) & (ci < n) & (ri >= 0) & (ri < n)
    flat = ri[ok] * n + ci[ok]
    s = np.bincount(flat, weights=z[ok], minlength=n * n)
    c = np.bincount(flat, minlength=n * n)
    fixed = c > 0
    vals = np.zeros(n * n)
    vals[fixed] = s[fixed] / c[fixed]
    return fixed.reshape(n, n), vals.reshape(n, n)


def _upsample(c: np.ndarray) -> np.ndarray:
    n = c.shape[0]
    f = np.empty((2 * n - 1, 2 * n - 1))
    f[::2, ::2] = c
    f[1::2, ::2] = 0.5 * (c[:-1] + c[1:])
    f[::2, 1::2] = 0.5 * (c[:, :-1] + c[:, 1:])
    f[1::2, 1::2] = 0.25 * (c[:-1, :-1] + c[1:, :-1] + c[:-1, 1:] + c[1:, 1:])
    return f


def solve_block(x, y, z, x0, y0, size_m: float, P: GridParams) -> np.ndarray:
    """(x0, y0) 에서 시작하는 size_m 정사각형을 cell_m 간격 격자점으로 채운다. 행 = y 증가."""
    n = int(round(size_m / P.cell_m)) + 1
    levels = []
    cell, m = P.cell_m, n
    for _ in range(P.coarse_levels + 1):
        levels.append((cell, m))
        if (m - 1) % 2 or m < 9:
            break
        cell, m = cell * 2, (m - 1) // 2 + 1
    grid = None
    for depth, (cell, m) in enumerate(reversed(levels)):
        fixed, vals = _rasterize(x, y, z, x0, y0, cell, m)
        if grid is None:
            grid = np.full((m, m), float(z.mean()) if z.size else 0.0)
            iters = P.fine_iters * 2 ** (len(levels) - 1) * 4
        else:
            grid = _upsample(grid)
            iters = P.fine_iters * 2 ** (len(levels) - 1 - depth)
        grid[fixed] = vals[fixed]
        _relax(grid, fixed, iters, P.omega)
    return grid


@dataclass
class _Block:
    key: str
    grid: np.ndarray | None  # 넓힌 범위 격자 (float32), 등고선이 모자라면 None
    points: int


class ContourDem:
    """등고선 기반 표고. sample(x, y) 는 EPSG:5179 절대 좌표를 받는다 (Dem 과 같은 인터페이스)."""

    def __init__(self, source: ContourSource, cache_dir: Path, params: GridParams = GridParams(),
                 fallback=None, log=None):
        self.source = source
        self.cache_dir = cache_dir
        self.P = params
        self.fallback = fallback
        self.log = log
        self._blocks: dict[tuple[int, int], _Block] = {}
        self.used: dict[tuple[int, int], str] = {}
        self.fallback_blocks: set[tuple[int, int]] = set()

    # 블록 (bx, by) 의 핵심 범위: [bx*B, (bx+1)*B) — 넓힌 범위: 둘레 margin 포함
    def _extent(self, bx: int, by: int) -> tuple[float, float, float, float]:
        B, M = self.P.block_m, self.P.margin_m
        return (bx * B - M, by * B - M, (bx + 1) * B + M, (by + 1) * B + M)

    def block(self, bx: int, by: int) -> _Block:
        k = (bx, by)
        if k in self._blocks:
            return self._blocks[k]
        ext = self._extent(bx, by)
        pad = self.P.cell_m
        sel = self.source.select((ext[0] - pad, ext[1] - pad, ext[2] + pad, ext[3] + pad))
        key = hashlib.sha256(json.dumps({"algorithm": ALGORITHM, "params": asdict(self.P), "block": [bx, by],
                                          "contours": self.source.fingerprint(sel)}).encode()).hexdigest()
        path = self.cache_dir / f"b{bx}_{by}.npz"
        blk = None
        if path.exists():
            with np.load(path, allow_pickle=False) as zf:
                if str(zf["key"]) == key:
                    g = zf["grid"]
                    blk = _Block(key, g if g.size else None, int(zf["points"]))
        if blk is None:
            x, y, z = self.source.read_points(sel, (ext[0] - pad, ext[1] - pad, ext[2] + pad, ext[3] + pad),
                                              self.P.densify_m)
            if z.size >= self.P.min_points:
                grid = solve_block(x, y, z, ext[0], ext[1], ext[2] - ext[0], self.P).astype(np.float32)
            else:
                grid = None
            blk = _Block(key, grid, int(z.size))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.stem + ".tmp.npz")
            np.savez_compressed(tmp, key=key, grid=grid if grid is not None else np.empty(0, np.float32),
                                points=blk.points)
            os.replace(tmp, path)
            if self.log:
                self.log(f"표고 블록 {bx},{by}: 등고선 점 {blk.points}개" + ("" if grid is not None else " — 부족, 보조 DEM"))
        self._blocks[k] = blk
        return blk

    def blocks_for(self, extent) -> list[tuple[int, int]]:
        """extent(EPSG:5179) 의 표본에 쓰이는 블록 목록."""
        B, M = self.P.block_m, self.P.margin_m
        x0, y0, x1, y1 = extent
        bxs = range(math.floor((x0 - M) / B), math.floor((x1 + M) / B) + 1)
        bys = range(math.floor((y0 - M) / B), math.floor((y1 + M) / B) + 1)
        return [(bx, by) for bx in bxs for by in bys]

    def prepare(self, extent) -> str:
        """extent 에 필요한 블록을 미리 만들고, 그 블록 열쇠들의 지문을 돌려준다(입력 해시용)."""
        h = hashlib.sha256()
        for bx, by in self.blocks_for(extent):
            blk = self.block(bx, by)
            h.update(f"{bx},{by}={blk.key}\n".encode())
        return h.hexdigest()

    @staticmethod
    def _ramp(t: np.ndarray) -> np.ndarray:
        return np.clip(t, 0.0, 1.0)

    def sample(self, x, y) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        shape = x.shape
        x, y = x.ravel(), y.ravel()
        B, M, c = self.P.block_m, self.P.margin_m, self.P.cell_m
        acc = np.zeros(x.size)
        wsum = np.zeros(x.size)
        # 점마다 넓힌 범위가 덮는 블록(최대 2×2)을 섞는다. 가중치는 블록 경계 ±margin 에서 0→1 선형.
        bx_lo = np.floor((x - M) / B).astype(np.int64)
        by_lo = np.floor((y - M) / B).astype(np.int64)
        for dx in (0, 1):
            for dy in (0, 1):
                bx, by = bx_lo + dx, by_lo + dy
                core_x0, core_y0 = bx * B, by * B
                wx = np.minimum(self._ramp((x - (core_x0 - M)) / (2 * M)),
                                self._ramp(((core_x0 + B + M) - x) / (2 * M)))
                wy = np.minimum(self._ramp((y - (core_y0 - M)) / (2 * M)),
                                self._ramp(((core_y0 + B + M) - y) / (2 * M)))
                w = wx * wy
                live = w > 0
                if not live.any():
                    continue
                keys = np.unique(np.stack([bx[live], by[live]], axis=1), axis=0)
                for kbx, kby in keys:
                    sel = live & (bx == kbx) & (by == kby)
                    blk = self.block(int(kbx), int(kby))
                    self.used[(int(kbx), int(kby))] = blk.key
                    if blk.grid is None:
                        if self.fallback is None:
                            continue
                        self.fallback_blocks.add((int(kbx), int(kby)))
                        v = self.fallback.sample(x[sel], y[sel])
                    else:
                        g = blk.grid
                        gx = (x[sel] - (kbx * B - M)) / c
                        gy = (y[sel] - (kby * B - M)) / c
                        n = g.shape[0]
                        c0 = np.clip(np.floor(gx).astype(np.int64), 0, n - 2)
                        r0 = np.clip(np.floor(gy).astype(np.int64), 0, n - 2)
                        fc, fr = gx - c0, gy - r0
                        v = (g[r0, c0] * (1 - fc) * (1 - fr) + g[r0, c0 + 1] * fc * (1 - fr)
                             + g[r0 + 1, c0] * (1 - fc) * fr + g[r0 + 1, c0 + 1] * fc * fr)
                    ok = np.isfinite(v)
                    idx = np.nonzero(sel)[0][ok]
                    acc[idx] += w[idx] * v[ok]
                    wsum[idx] += w[idx]
        out = np.full(x.size, np.nan)
        good = wsum > 1e-9
        out[good] = acc[good] / wsum[good]
        return out.reshape(shape)

    def describe(self) -> dict:
        return {
            "files": [f"{self.source.root.name}/{p.name}" for p in self.source.paths],
            "crs": ["EPSG:5179"],
            "resolution_m": [self.P.cell_m],
            "method": f"{ALGORITHM}: 1/5,000 등고선 조화 보간, 블록 {self.P.block_m} m · 섞는 폭 {2 * self.P.margin_m} m",
            "blocks": len(self.used),
            "fallbackBlocks": sorted(f"{a},{b}" for a, b in self.fallback_blocks),
        }
