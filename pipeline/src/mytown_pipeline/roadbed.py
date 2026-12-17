"""도로면을 펴서 지형 메시에 끼워 넣기 (ADR-0033).

지형 메시는 8 m 격자라 절토·성토 비탈 옆 도로에서는 정점이 노면과 비탈에 번갈아 걸려 도로가 톱니처럼 튄다.
표고 자료(브이월드 DEM, ADR-0032)에는 평평한 노면이 들어 있으므로, 거기서 도로마다 종단 높이를 읽어 도로면을 만들고
도로가 지나는 지형 칸만 '도로면 + 나머지 땅'으로 다시 나눈다.

- 표고 자료와 지형 격자 간격은 바꾸지 않는다 (ADR-0018·0032). 도로에 닿지 않는 칸은 그대로다.
- 칸 모서리 정점은 도로면 밖이면 지형 메시와 같은 높이이므로 옆 칸과 틈이 없다.
- 노면 높이 = 도로중심선을 따라 2 m 마다 차도 폭 안 표고의 중앙값 → 앞뒤 창으로 고르게.
- 가로 기울기는 4차로쯤 이상인 도로만 같은 자리의 표고에서 읽고, 좁은 길은 평평하게 둔다(추정).
- 다리 밑 땅을 잰 표고라 짧게 꺼진 곳은 양 끝 높이로 잇는다(추정). 하천 위는 손대지 않는다 (ADR-0019 교량 보류).
- 한 도로폭 안에 높이가 다른 평평한 면이 있으면(지하차도 진입부 옆 차로, 고가 옆 땅) 노면 높이와 다른 쪽은 펴지 않고
  지형 그대로 둔다. 차도의 절반 넘게 한 높이가 아닌 자리는 도로폭 전체를 그대로 둔다.
- 한 점의 높이는 가까운(150 m 안) 도로와 표고만으로 정해진다 → 어느 동을 만들든 같은 값 (ADR-0006).

같은 입력이면 같은 바이트 (AG-05): 순서는 도로 좌표와 칸 번호로만 정한다.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import shapely

from .config import BuildParams
from .gltf import Primitive
from .roads import PARTNER_MAX_DEG, Road, _away, _key, drape

ALGORITHM = "roadbed-v2"
STATION_M = 2.0  # 종단 높이를 읽는 간격
ACROSS = 7  # 차도 폭 안에서 읽는 점 수
EDGE_IN_M = 0.7  # 차도 가장자리에서 이만큼 안쪽까지만 읽는다 (비탈이 섞이지 않게)
REACH_M = 100.0  # 이어진 도로 쪽으로 종단을 넓혀 보는 거리 — 다리 잇기 길이보다 길고 자료 여유(150 m)보다 짧게
CONFLICT_DZ_M = 0.8  # 겹치는 두 도로의 높이 차가 이보다 크면 다른 높이의 도로로 본다 (입체교차·옹벽)
CONFLICT_GAP_M = 0.4  # 높이가 다른 도로면 사이에 두는 틈 — 이 폭이 옹벽이 된다
COVER_TOL_M = 0.15
DIP_GRADE = 0.15  # 이보다 급하게 꺼졌다 올라오면 다리로 본다 (2차로 이상 도로)
DIP_MIN_DEPTH_M = 1.5
DIP_MAX_GRADE = 0.12  # 이은 뒤의 경사 상한
LEVEL_TOL_M = 0.5  # 노면과 같은 높이로 보는 차이 — 중심에서 멀수록 가로 기울기(CROSS_SLOPE)만큼 더 준다
CROSS_SLOPE = 0.06
TILT_MAX = 0.08  # 가로 기울기 상한
EVEN_MIN_HALF_M = 4.0  # 차도 절반 폭이 이 이상이면(4차로쯤부터) 차도가 한 높이인지 본다
EVEN_MIN_PART = 0.5  # 차도에서 읽은 점 가운데 한 높이인 비율이 이보다 작으면 노면을 모르는 자리
SIDE_MIN_HALF_M = 6.0  # 도로면 절반 폭이 이 이상이면 폭 안에 높이가 다른 면이 있는지 본다
SIDE_DZ_M = 0.6
SIDE_FLAT = 0.15  # 가로 기울기가 이보다 완만해야 '다른 면' (비탈이면 도로 자리가 어긋난 것이라 펴 둔다)
SIDE_MIN_M = 4  # 다른 면의 가로 폭
SIDE_RUN = 5  # 다른 면이 이어지는 점 수 (STATION_M 간격)
EDGE_STEP_M = 6.0  # 도로면 가장자리 정점 간격
BLOCK = 8  # 도로면 도형을 잘라 다루는 칸 묶음


def _stations(coords: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """선을 따라 STATION_M 간격의 점, 왼쪽 법선, 시작점에서 거리. 끝점을 포함한다."""
    seg = np.hypot(*np.diff(coords, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(1, int(round(cum[-1] / STATION_M)))
    s = np.linspace(0.0, cum[-1], n + 1)
    p = np.column_stack([np.interp(s, cum, coords[:, 0]), np.interp(s, cum, coords[:, 1])])
    d = np.gradient(p, axis=0)
    d /= np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
    return p, np.column_stack([-d[:, 1], d[:, 0]]), s


def find_dips(s: np.ndarray, z: np.ndarray, max_len: float) -> list[tuple[int, int]]:
    """급하게 꺼졌다 올라오는 구간 [(왼쪽 점, 오른쪽 점)]. 두 점은 꺼지기 전·올라온 뒤의 점이다."""
    if len(s) < 4:
        return []
    g = np.diff(z) / np.maximum(np.diff(s), 1e-9)
    sign = np.where(g < -DIP_GRADE, -1, np.where(g > DIP_GRADE, 1, 0))
    runs: list[list[int]] = []  # [부호, 처음, 끝] — 같은 부호가 3칸 안에 이어지면 한 무리
    for i in np.nonzero(sign)[0].tolist():
        if runs and runs[-1][0] == sign[i] and i - runs[-1][2] <= 3:
            runs[-1][2] = i
        else:
            runs.append([int(sign[i]), i, i])
    out, k = [], 0
    while k < len(runs):
        sg, a, _ = runs[k]
        hit = None
        if sg < 0:
            for m in range(k + 1, len(runs)):
                if runs[m][0] < 0:
                    continue
                b = runs[m][2] + 1
                length = s[b] - s[a]
                if length > max_len:
                    break
                line = z[a] + (z[b] - z[a]) * (s[a:b + 1] - s[a]) / length
                if abs(z[b] - z[a]) <= DIP_MAX_GRADE * length + 0.5 and (line - z[a:b + 1]).max() >= DIP_MIN_DEPTH_M:
                    hit = (m, b)
                    break
        if hit is None:
            k += 1
        else:
            out.append((max(a - 2, 0), min(hit[1] + 2, len(s) - 1)))
            k = hit[0] + 1
    return out


def _skew_dips(s: np.ndarray, z: np.ndarray, span: np.ndarray, max_len: float) -> list[tuple[int, int]]:
    """노면을 모르는 구간(z 가 NaN) 가운데 비스듬한 굴다리 위로 볼 곳 [(앞 점, 뒤 점)].

    앞뒤 노면을 곧게 이은 선이 완만하고, 그 사이 차도 폭 안의 표고가 선보다 꺼지기만 하고 솟지 않는 곳이다.
    span: 점마다 (가장 낮은 표고, 가장 높은 표고, 노면을 모르는 자리인지).
    """
    e = np.flatnonzero(np.diff(np.concatenate([[0], (span[:, 2] > 0).astype(np.int8), [0]])))
    out = []
    for i, j in zip(e[::2].tolist(), e[1::2].tolist()):
        a, b = i - 1, j
        if a < 0 or b >= len(s) or not (np.isfinite(z[a]) and np.isfinite(z[b])) or s[b] - s[a] > max_len:
            continue
        line = z[a] + (z[b] - z[a]) * (s[i:j] - s[a]) / (s[b] - s[a])
        if (abs(z[b] - z[a]) <= DIP_MAX_GRADE * (s[b] - s[a]) + 0.5 and (line - span[i:j, 0]).max() >= DIP_MIN_DEPTH_M
                and (span[i:j, 1] - line).max() <= DIP_MIN_DEPTH_M):
            out.append((a, b))
    return out


def _persist(m: np.ndarray, run: int, axis: int) -> np.ndarray:
    """axis 방향으로 run 칸 넘게 이어진 참만 남긴다."""
    m = np.moveaxis(m, axis, 0)
    pad = np.zeros((1, *m.shape[1:]), dtype=np.int64)
    c = np.concatenate([pad, np.cumsum(m, axis=0)])
    out = np.zeros(m.shape, dtype=bool)
    if len(m) >= run:
        full = c[run:] - c[:-run] == run  # full[i]: i … i+run-1 이 모두 참
        for k in range(run):
            out[k:k + len(full)] |= full
    return np.moveaxis(out, 0, axis)


def _short_runs(m: np.ndarray, most: int) -> np.ndarray:
    """가로줄마다 이어진 참 가운데 most 칸을 넘지 않는 무리. 줄 끝에 닿은 무리는 이어지는 길이를 몰라 절반까지만."""
    out, last = np.zeros(m.shape, dtype=bool), m.shape[1]
    for i in np.flatnonzero(m.any(axis=1)):
        e = np.flatnonzero(np.diff(np.concatenate([[0], m[i].astype(np.int8), [0]])))
        for a, b in zip(e[::2], e[1::2]):
            out[i, a:b] = b - a <= (most if a > 0 and b < last else most // 2)
    return out


def _tilt(off: np.ndarray, v: np.ndarray) -> np.ndarray:
    """자리마다 가로 기울기: 두 점씩 이은 기울기의 중앙값 — 비탈에 걸친 점 한둘에 끌려가지 않는다. 다른 높이의 점은 NaN."""
    i, j = np.triu_indices(len(off), 1)
    g = (v[j] - v[i]) / (off[j] - off[i])[:, None]
    out, ok = np.zeros(v.shape[1]), np.isfinite(g).sum(axis=0) >= 3
    out[ok] = np.clip(np.nanmedian(g[:, ok], axis=0), -TILT_MAX, TILT_MAX)
    return out


def side_levels(dev: np.ndarray, v: np.ndarray, off: np.ndarray) -> np.ndarray:
    """가로 1 m × 세로 점 격자에서 노면과 높이가 다른 평평한 면과 거기 이어진 벽. dev = 표고 − 노면, v = 표고."""
    apart = np.abs(dev) > SIDE_DZ_M + 0.02 * np.abs(off)[:, None]
    slope = np.abs(np.gradient(v, axis=0)) / (off[1] - off[0])
    level = _persist(_persist(apart & (slope < SIDE_FLAT), SIDE_MIN_M, 0), SIDE_RUN, 1)
    out = level.copy()  # 다른 면에서 노면 쪽·바깥쪽으로 높이가 다른 데까지 넓힌다
    for i in range(1, len(off)):
        out[i] |= out[i - 1] & apart[i]
    for i in range(len(off) - 2, -1, -1):
        out[i] |= out[i + 1] & apart[i]
    return out


def smooth_profile(s_at: np.ndarray, s: np.ndarray, z: np.ndarray, half: float) -> np.ndarray:
    """s_at 에서의 고른 높이: 앞뒤 half 안의 점에 직선을 맞춘 값 (가까울수록 무겁게). 끝에서도 치우치지 않는다."""
    out = np.empty(len(s_at))
    for i, c in enumerate(s_at):
        a, b = np.searchsorted(s, c - half, "left"), np.searchsorted(s, c + half, "right")
        d, v = s[a:b] - c, z[a:b]
        w = np.cos(np.clip(d / half, -1, 1) * np.pi / 2) ** 2 + 1e-6
        sw, sd, sv = w.sum(), (w * d).sum(), (w * v).sum()
        sdd, sdv = (w * d * d).sum(), (w * d * v).sum()
        den = sw * sdd - sd * sd
        out[i] = (sv * sdd - sd * sdv) / den if den > 1e-6 * sw * sw else sv / sw
    return out


class Roadbed:
    """도로면의 자리와 높이. 좌표는 동 지역 좌표(원점이 타일 크기의 배수라 격자가 전역 격자와 같다)."""

    def __init__(self, roads: list[Road], params: BuildParams, sample, area, water=None):
        """sample(x, y): 표고(결측 NaN). area: 이 범위 안 도로만 높이를 읽는다. water: 도로면을 만들지 않을 하천 면."""
        self.P = params
        self.sample = sample
        self.water = water if water is not None and not water.is_empty else None
        self.counts: dict[str, float] = {"roads": 0, "bridgedDips": 0, "bridgedM": 0.0, "dipsOverWater": 0,
                                         "separatedPairs": 0, "unevenM": 0.0, "otherLevelM2": 0.0}
        use = [r for r in roads if r.paved and r.width >= params.roadbed_min_width_m]
        lines = [shapely.LineString(r.coords) for r in use]
        reach = area.buffer(REACH_M + 20.0)
        shapely.prepare(reach)
        self.roads = [r for r, g in zip(use, lines) if reach.intersects(g)]
        self._profiles(reach)
        self._polygons(area)

    # ---- 종단 높이 -------------------------------------------------------------------------------------
    def _profiles(self, reach) -> None:
        P = self.P
        st = [_stations(r.coords) for r in self.roads]
        raw, uneven, tilt = [], [], []  # 높이, 노면을 모르는 자리, 가로 기울기(왼쪽이 높으면 +)
        span = []  # 차도 폭 안의 가장 낮은·높은 표고
        for r, (p, n, _) in zip(self.roads, st):
            hw = max(min(r.carriage or r.width, r.width) / 2 - EDGE_IN_M, 0.5)
            off = np.linspace(-hw, hw, ACROSS)
            z, bad, c = np.full(len(p), np.nan), np.zeros(len(p), dtype=bool), np.zeros(len(p))
            lohi = np.full((len(p), 2), np.nan)
            near = shapely.contains_xy(reach, p[:, 0], p[:, 1])
            if near.any():
                q = p[near][None] + n[near][None] * off[:, None, None]
                v = np.asarray(self.sample(q[..., 0].ravel(), q[..., 1].ravel()), dtype=np.float64).reshape(ACROSS, -1)
                z[near] = np.median(v, axis=0)  # 하나라도 결측이면 NaN
                lohi[near] = np.column_stack([v.min(axis=0), v.max(axis=0)])
                if hw + EDGE_IN_M >= EVEN_MIN_HALF_M:
                    same = np.abs(v - z[near]) <= LEVEL_TOL_M + CROSS_SLOPE * np.abs(off)[:, None]
                    part = _persist(same.mean(axis=0) < EVEN_MIN_PART, 3, 0)
                    for _ in range(2):  # 벽·비탈이 비스듬히 걸치는 앞뒤 4 m 도 함께
                        part = part | np.append(part[1:], False) | np.append(False, part[:-1])
                    bad[near] = part
                    c[near] = _tilt(off, np.where(same, v, np.nan))
                    z[bad] = np.nan  # 이웃 자리의 높이로 잇는다
            raw.append(z)
            uneven.append(bad)
            tilt.append(c)
            span.append(np.column_stack([lohi, bad]))
        ends = defaultdict(list)
        for k, r in enumerate(self.roads):
            ends[_key(r.coords[0])].append((k, 0))
            ends[_key(r.coords[-1])].append((k, 1))

        def partner(k: int, end: int):
            """이 끝에서 가장 곧게 이어지는 도로 (번호, 그 도로의 끝)."""
            c = self.roads[k].coords if end == 0 else self.roads[k].coords[::-1]
            d, best, ang = _away(c), None, np.cos(np.radians(PARTNER_MAX_DEG))
            for m, e in ends[_key(c[0])]:
                if m == k:
                    continue
                o = self.roads[m].coords if e == 0 else self.roads[m].coords[::-1]
                cos = float(np.dot(d, -_away(o)))
                if cos > ang + 1e-9:
                    best, ang = (m, e), cos
            return best

        def walk(k: int, end: int):
            """끝에서 바깥으로 REACH_M 까지: 거리(0 부터), 높이, 점, 가로 기울기(k 의 방향으로 본 값), 폭 안의 범위."""
            ds, zs, ps, cs, hs, dist, seen = [], [], [], [], [], 0.0, {k}
            cur = partner(k, end)
            while cur is not None and dist < REACH_M and cur[0] not in seen:
                m, e = cur
                seen.add(m)
                p, _, s = st[m]
                z, c, h = raw[m], tilt[m], span[m]
                if e == 1:
                    p, z, c, h, s = p[::-1], z[::-1], -c[::-1], h[::-1], s[-1] - s[::-1]
                keep = (s > 1e-6) & (dist + s <= REACH_M)
                ds.append(dist + s[keep])
                zs.append(z[keep])
                ps.append(p[keep])
                cs.append(c[keep] if end == 1 else -c[keep])
                hs.append(h[keep])
                dist += float(s[-1])
                cur = partner(m, 1 - e)
            if not ds:
                return np.zeros(0), np.zeros(0), np.zeros((0, 2)), np.zeros(0), np.zeros((0, 3))
            return np.concatenate(ds), np.concatenate(zs), np.vstack(ps), np.concatenate(cs), np.vstack(hs)

        self.s, self.z, self.grade, self.tilt, self.p, keep = [], [], [], [], [], []
        self.trim: list = []  # 도로마다 펴지 않을 자리 (없으면 None)
        for k, r in enumerate(self.roads):
            p, _, s = st[k]
            if not np.isfinite(raw[k]).any():
                continue
            (sa, za, pa, ca, ha), (sb, zb, pb, cb, hb) = walk(k, 0), walk(k, 1)
            es = np.concatenate([-sa[::-1], s, s[-1] + sb])
            ez = np.concatenate([za[::-1], raw[k], zb])
            ep = np.vstack([pa[::-1], p, pb])
            ec = np.concatenate([ca[::-1], tilt[k], cb])
            eh = np.vstack([ha[::-1], span[k], hb])
            bridged = np.zeros(len(s), dtype=bool)
            if r.lanes >= 2:
                skew = _skew_dips(es, ez, eh, P.roadbed_bridge_max_m)
            ok = np.isfinite(ez)
            if r.lanes >= 2:
                for a, b in skew:
                    ok[a:b + 1] = True
                at = np.cumsum(ok) - 1
                skew = [(int(at[a]), int(at[b])) for a, b in skew]
            es, ez, ep, ec = es[ok], ez[ok].copy(), ep[ok], ec[ok].copy()
            if r.lanes >= 2:
                for a, b in skew:  # 먼저 곧게 이어 두어야 꺼진 곳 찾기가 이 구간을 건너본다
                    ez[a:b + 1] = np.interp(es[a:b + 1], es[[a, b]], ez[[a, b]])
                for a, b in skew + find_dips(es, ez, P.roadbed_bridge_max_m):
                    inside = (es[a:b + 1] >= 0) & (es[a:b + 1] <= s[-1])
                    if self.water is not None and shapely.intersects(self.water, shapely.LineString(ep[a:b + 1])):
                        self.counts["dipsOverWater"] += int(inside.any())
                        continue
                    ez[a:b + 1] = np.interp(es[a:b + 1], es[[a, b]], ez[[a, b]])
                    ec[a:b + 1] = np.interp(es[a:b + 1], es[[a, b]], ec[[a, b]])
                    bridged |= (s >= es[a]) & (s <= es[b])
                    if inside.any():
                        self.counts["bridgedDips"] += 1
                        self.counts["bridgedM"] += float(np.ptp(es[a:b + 1][inside]))
            z = smooth_profile(s, es, ez, P.roadbed_smooth_m)
            c = smooth_profile(s, es, ec, P.roadbed_smooth_m) if np.any(ec) else np.zeros(len(s))
            far = ~np.isfinite(raw[k]) & ~uneven[k]  # 범위 밖이거나 결측인 자리는 가장 가까운 값
            if far.any():
                z[far], c[far] = np.interp(s[far], s[~far], z[~far]), np.interp(s[far], s[~far], c[~far])
            self.trim.append(self._trim(r, st[k], z, c, uneven[k] & ~bridged, bridged, np.isfinite(raw[k])))
            self.s.append(s)
            self.z.append(z)
            self.grade.append(np.gradient(z, s) if len(s) > 1 and s[-1] > 0 else np.zeros(len(s)))
            self.tilt.append(c)
            self.p.append(p)
            keep.append(r)
        self.roads = keep
        self.counts["roads"] = len(keep)
        self.lines = np.array([shapely.LineString(r.coords) for r in keep], dtype=object)
        self.half = np.array([max(r.width, r.carriage) / 2 + P.roadbed_shoulder_m for r in keep], dtype=np.float64)
        self.lane_half = np.array([min(r.carriage or r.width, r.width) / 2 for r in keep], dtype=np.float64)
        # 큰 도로가 먼저. 같으면 길이·좌표로 — 원자료 순서에 기대지 않는다 (동마다 순서가 달라도 같게)
        order = sorted(range(len(keep)), key=lambda k: (keep[k].lanes, round(keep[k].width, 2), round(self.s[k][-1], 2),
                                                       *np.round(keep[k].coords[0], 2).tolist()))
        self.rank = np.empty(len(keep), dtype=np.int64)
        self.rank[order] = np.arange(len(keep))
        # 모든 도로의 종단을 한 줄로 이어 한 번에 보간한다
        self._off = np.concatenate([[0.0], np.cumsum([s[-1] + 10.0 for s in self.s])]) if keep else np.zeros(1)
        self._gs = np.concatenate([s + o for s, o in zip(self.s, self._off)]) if keep else np.zeros(0)
        self._gz = np.concatenate(self.z) if keep else np.zeros(0)
        self._gc = np.concatenate(self.tilt) if keep else np.zeros(0)
        self._gg = np.concatenate(self.grade) if keep else np.zeros(0)

    def _trim(self, r: Road, st, z, tilt, uneven, bridged, known):
        """도로폭 안에서 펴지 않을 자리: 노면을 모르는 구간 전체와, 높이가 다른 평평한 면."""
        p, n, s = st
        half = max(r.width, r.carriage) / 2 + self.P.roadbed_shoulder_m
        m = int(np.ceil(half))
        off = np.arange(-m, m + 1, dtype=np.float64)
        drop = np.zeros((len(off), len(p)), dtype=bool)
        at = np.nonzero(known & ~bridged)[0]
        if half >= SIDE_MIN_HALF_M and len(at) >= SIDE_RUN:
            q = p[at][None] + n[at][None] * off[:, None, None]
            v = np.asarray(self.sample(q[..., 0].ravel(), q[..., 1].ravel()), dtype=np.float64).reshape(len(off), -1)
            level = z[at] + tilt[at] * off[:, None]
            v = np.where(np.isfinite(v), v, level)
            run = np.zeros((len(off), len(p)), dtype=bool)
            run[:, at] = side_levels(v - level, v, off)
            if r.lanes >= 2:  # 짧게 꺼진 면은 비스듬히 밑을 지나는 길이다 — 다리로 보고 편다
                low = np.zeros_like(run)
                low[:, at] = v < level
                run &= ~_short_runs(run & low, int(self.P.roadbed_bridge_max_m / STATION_M))
            drop |= run
            self.counts["otherLevelM2"] += float(run.sum() * s[-1] / max(len(s) - 1, 1))
        drop[:, uneven] = True
        self.counts["unevenM"] += float(uneven.sum() * s[-1] / max(len(s) - 1, 1))
        if not drop.any():
            return None
        t = np.column_stack([n[:, 1], -n[:, 0]]) * (s[-1] / max(len(s) - 1, 1) / 2 + 0.1)
        quads = []
        for i in np.nonzero(drop.any(axis=0))[0]:
            e = np.flatnonzero(np.diff(np.concatenate([[0], drop[:, i].astype(np.int8), [0]])))
            for a, b in zip(e[::2], e[1::2]):  # a … b-1 이 한 무리. 폭 끝에 닿으면 도로면 밖까지
                lo = off[a] - (1.5 if a == 0 else 0.5)
                hi = off[b - 1] + (1.5 if b == len(off) else 0.5)
                quads.append([p[i] + n[i] * lo - t[i], p[i] + n[i] * hi - t[i], p[i] + n[i] * hi + t[i], p[i] + n[i] * lo + t[i]])
        g = shapely.union_all(shapely.polygons(np.array(quads)))
        g = g.buffer(1.0, quad_segs=2).buffer(-2.0, quad_segs=2).buffer(1.0, quad_segs=2).simplify(0.4)  # 들쭉날쭉한 가장자리를 고르게
        return None if g.is_empty else g

    def _level(self, k, x, y, pts):
        """도로 k(배열)의 노면 높이를 점마다: (중심선에서 거리, 선을 따라간 자리, 높이, 진행 방향)."""
        line = self.lines[k]
        d, at = shapely.distance(line, pts), shapely.line_locate_point(line, pts)
        a = shapely.line_interpolate_point(line, np.maximum(at - 0.5, 0))
        b = shapely.line_interpolate_point(line, at + 0.5)
        t = np.column_stack([shapely.get_x(b) - shapely.get_x(a), shapely.get_y(b) - shapely.get_y(a)])
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        m = shapely.line_interpolate_point(line, at)
        side = np.clip(t[:, 0] * (y - shapely.get_y(m)) - t[:, 1] * (x - shapely.get_x(m)), -self.half[k], self.half[k])
        g = at + self._off[k]
        return d, at, np.interp(g, self._gs, self._gz) + np.interp(g, self._gs, self._gc) * side, t

    # ---- 도로면 자리 -----------------------------------------------------------------------------------
    def _polygons(self, area) -> None:
        if not self.roads:
            self.polys = np.zeros(0, dtype=object)
            return
        polys = np.array([g.buffer(h, quad_segs=3).simplify(0.05) for g, h in zip(self.lines, self.half)], dtype=object)
        lanes = np.array([g.buffer(h, quad_segs=3).simplify(0.05) for g, h in zip(self.lines, self.lane_half)], dtype=object)
        for k, g in enumerate(self.trim):
            if g is not None:
                polys[k], lanes[k] = shapely.difference(polys[k], g), shapely.difference(lanes[k], g)
        tree = shapely.STRtree(polys)
        cuts = defaultdict(list)
        reach = 2 * CONFLICT_GAP_M  # 거의 닿는 도로도 나눈다 — 한 면으로 합쳐지면 사이가 비탈이 된다
        i, j = tree.query(polys, predicate="dwithin", distance=reach)
        for a, b in sorted((int(a), int(b)) for a, b in zip(i, j) if self.rank[a] > self.rank[b]):
            # b(작은 도로)의 가로 단면이 a 와 겹치는 자리에서 높이를 견준다. a 의 끝 너머는 이어지는 도로라 보지 않는다
            pb = self.p[b]
            d = np.gradient(pb, axis=0) if len(pb) > 1 else np.zeros_like(pb)
            d /= np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
            side = np.column_stack([-d[:, 1], d[:, 0]]) * (self.half[b] + reach)
            over = shapely.intersects(shapely.linestrings(np.stack([pb - side, pb + side], axis=1)), polys[a])
            if not over.any():
                continue
            _, at, za, _ = self._level(np.full(len(pb), a), pb[:, 0], pb[:, 1], shapely.points(pb))
            over &= (at > 0.05) & (at < self.s[a][-1] - 0.05)
            apart = over & (np.abs(za - self.z[b]) > CONFLICT_DZ_M)
            if apart.any():
                zone = shapely.union_all(shapely.points(pb[apart]).tolist()).buffer(self.half[b] + reach + 1.5, quad_segs=2)
                # 차도가 길가보다 먼저, 같은 종류끼리는 큰 도로가 먼저 (지면 그림도 길가 위에 차도를 칠한다)
                wide, core = (g.buffer(CONFLICT_GAP_M, quad_segs=3) for g in (polys[a], lanes[a]))
                cuts[b].append(shapely.intersection(shapely.union(shapely.difference(wide, lanes[b]), core), zone))
                mine = shapely.difference(shapely.intersection(lanes[b], zone), core)
                if not mine.is_empty:
                    cuts[a].append(mine.buffer(CONFLICT_GAP_M, quad_segs=3))
                self.counts["separatedPairs"] += 1
        for b in sorted(cuts):
            polys[b] = shapely.difference(polys[b], shapely.union_all(cuts[b]))
        self.polys = polys
        self.area = area

    def corridor(self, min_lanes: int = 0):
        """도로면 전체 (하천 위는 뺌)."""
        sel = [g for g, r in zip(self.polys, self.roads) if r.lanes >= min_lanes and not g.is_empty]
        g = shapely.union_all(sel) if sel else shapely.Polygon()
        g = g.intersection(self.area) if sel else g
        if self.water is not None and not g.is_empty:
            g = g.difference(self.water)
        return shapely.segmentize(g, EDGE_STEP_M)

    def height(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """도로면 위 점의 높이와 법선. 겹치는 도로는 큰 도로를 따르고, 높이가 비슷한 이웃 도로와는 부드럽게 섞는다."""
        n = len(x)
        z, normal = np.full(n, np.nan), np.tile([0.0, 0.0, 1.0], (n, 1))
        if not n or not self.roads:
            return z, normal
        pts = shapely.points(x, y)
        reach = self.half * 1.15 + 1.2
        ri, pi = shapely.STRtree(pts).query(self.lines, predicate="dwithin", distance=reach)
        order = np.lexsort((self.rank[ri], pi))
        ri, pi = ri[order], pi[order]
        pt = pts[pi]
        d, at, zi, way = self._level(ri, np.asarray(x)[pi], np.asarray(y)[pi], pt)
        # 기준 도로: 차도가 덮는 도로 → 길가까지 덮는 도로 (같으면 큰 도로) → 가장자리가 가장 가까운 도로
        level = np.where(d <= self.lane_half[ri] + COVER_TOL_M, 0, np.where(d <= self.half[ri] + COVER_TOL_M, 1, 2))
        away = np.zeros(len(ri), dtype=bool)  # 그 도로를 펴지 않는 자리의 점은 그 도로를 따르지 않는다
        for k in np.unique(ri):
            if self.trim[k] is not None:
                m = ri == k
                away[m] = shapely.contains(self.trim[k].buffer(-0.05), pt[m])
        level = np.where(away, 3, level)
        first = np.lexsort((np.where(level < 2, -self.rank[ri].astype(np.float64), d - self.half[ri]), level, pi))
        u, k = np.unique(pi[first], return_index=True)
        ref = np.full(n, -1, dtype=np.int64)
        ref[u] = first[k]
        rp = ref[pi]
        w = np.clip(1 - d / reach[ri], 0, None) ** 2 / (d + 0.3)
        w *= (np.abs(zi - zi[rp]) <= CONFLICT_DZ_M) & ~away
        lower = self.rank[ri] < self.rank[ri[rp]]  # 작은 도로는 큰 도로 가운데로 갈수록 덜 섞는다
        w = np.where(lower, w * np.clip(d[rp] / self.half[ri[rp]], 0, 1) ** 2, w)
        sw = np.bincount(pi, w, n)
        good = sw > 1e-12
        z[good] = np.bincount(pi, w * zi, n)[good] / sw[good]
        has = ref >= 0
        z[has & ~good] = zi[ref[has & ~good]]
        r, t = ref[has], way[ref[has]]
        g, c = (np.interp(at[r] + self._off[ri[r]], self._gs, q) for q in (self._gg, self._gc))
        v = np.column_stack([-g * t[:, 0] + c * t[:, 1], -g * t[:, 1] - c * t[:, 0], np.ones(len(g))])
        normal[has] = v / np.linalg.norm(v, axis=1, keepdims=True)
        return z, normal

    def report(self) -> dict:
        P = self.P
        return {"available": True, "algorithm": ALGORITHM, "basis": "estimated",
                "counts": {k: round(v, 1) for k, v in sorted(self.counts.items())},
                "assumed": {"minWidthM": P.roadbed_min_width_m, "shoulderM": P.roadbed_shoulder_m,
                            "smoothHalfWindowM": P.roadbed_smooth_m, "bridgeMaxM": P.roadbed_bridge_max_m,
                            "midMinLanes": P.roadbed_mid_min_lanes}}


class RoadbedMesh:
    """격자 간격 하나에서 도로가 지나는 칸들의 삼각형. 나머지 칸은 지형 메시(terrain.py)가 그대로 그린다."""

    def __init__(self, bed: Roadbed, step: float, grid_sample, min_lanes: int = 0):
        """grid_sample(x, y): 지형 메시가 쓰는 격자 정점 높이 (결측을 채운 값)."""
        self.step = step
        self.grid_sample = grid_sample
        corr = bed.corridor(min_lanes)
        self.keys = np.zeros(0, dtype=np.int64)  # 도로가 지나는 칸 번호 (오름차순)
        self.start = np.zeros(1, dtype=np.int64)
        self.tri = np.zeros((0, 3, 3))
        self.nrm = np.zeros((0, 3, 3))
        if corr.is_empty:
            return
        ix, iy, part = self._cells(corr)
        box = shapely.box(ix * step, iy * step, (ix + 1) * step, (iy + 1) * step)
        road, land = shapely.intersection(box, part), shapely.difference(box, part)
        tris, cell, is_road = [], [], []
        for flag, geoms in ((True, road), (False, land)):
            g, owner = shapely.get_parts(geoms, return_index=True)
            ok = (shapely.get_type_id(g) == 3) & (shapely.area(g) > 1e-6)
            g, owner = g[ok], owner[ok]
            t, k = shapely.get_parts(shapely.constrained_delaunay_triangles(g), return_index=True)
            c = shapely.get_coordinates(t).reshape(-1, 4, 2)[:, :3]
            tris.append(c)
            cell.append(owner[k])
            is_road.append(np.full(len(c), flag))
        c, cell, is_road = np.concatenate(tris), np.concatenate(cell), np.concatenate(is_road)
        area2 = ((c[:, 1, 0] - c[:, 0, 0]) * (c[:, 2, 1] - c[:, 0, 1])
                 - (c[:, 2, 0] - c[:, 0, 0]) * (c[:, 1, 1] - c[:, 0, 1]))
        c[area2 < 0] = c[area2 < 0][:, ::-1]  # 위에서 볼 때 반시계
        keep = np.abs(area2) > 1e-7
        c, cell, is_road = c[keep], cell[keep], is_road[keep]
        key = _cell_key(ix, iy)
        order = np.argsort(key[cell], kind="stable")
        c, cell, is_road = c[order], cell[order], is_road[order]
        self.keys, self.start = np.unique(key[cell], return_index=True)
        self.start = np.append(self.start, len(c))

        # 정점 높이: 도로면과 그 가장자리는 노면 높이, 칸 모서리는 지형 메시와 같은 높이
        v = c.reshape(-1, 2)
        on_road = np.repeat(is_road, 3)
        g = np.round(v / step)
        corner = ~on_road & (np.abs(v - g * step).max(axis=1) < 1e-6)
        z, nrm = np.empty(len(v)), np.empty((len(v), 3))
        z[corner] = grid_sample(g[corner, 0] * step, g[corner, 1] * step)
        edge = ~corner
        z[edge], n_road = bed.height(v[edge, 0], v[edge, 1])
        lost = np.zeros(len(v), dtype=bool)
        lost[edge] = ~np.isfinite(z[edge])
        if lost.any():  # 도로 높이를 모르는 자리는 지형 그대로
            z[lost] = drape(v[lost, 0], v[lost, 1], step, grid_sample)[0]
        nrm[edge] = n_road
        land_v = ~on_road  # 도로 밖 면의 음영은 지형 격자의 법선을 따라 옆 칸과 이어진다
        nrm[land_v] = drape(v[land_v, 0], v[land_v, 1], step, grid_sample)[1]
        self.tri = np.column_stack([v, z]).reshape(-1, 3, 3)
        self.nrm = nrm.reshape(-1, 3, 3)
        self.road = is_road

    def _cells(self, corr):
        """도로면에 닿는 칸 번호와 그 둘레에서 잘라 낸 도로면. 큰 도형을 칸마다 자르면 느려서 묶음으로 먼저 자른다."""
        size = BLOCK * self.step
        x0, y0, x1, y1 = corr.bounds
        bx, by = np.meshgrid(np.arange(np.floor(x0 / size), np.floor(x1 / size) + 1),
                             np.arange(np.floor(y0 / size), np.floor(y1 / size) + 1))
        bx, by = bx.ravel(), by.ravel()
        blocks = shapely.box(bx * size, by * size, (bx + 1) * size, (by + 1) * size)
        parts = shapely.get_parts(corr)
        pi, bi = shapely.STRtree(blocks).query(parts, predicate="intersects")
        near = np.unique(bi)
        shapely.prepare(corr)
        # 칸 하나만큼 넓혀 잘라 묶음 경계의 칸도 온전한 도로면을 본다
        pad = self.step
        wide = shapely.box(bx[near] * size - pad, by[near] * size - pad, (bx[near] + 1) * size + pad,
                           (by[near] + 1) * size + pad)
        groups = defaultdict(list)
        for p, b in sorted(zip(pi.tolist(), bi.tolist())):
            groups[b].append(p)
        local = []
        for b, w in zip(near.tolist(), wide):
            pieces = [shapely.clip_by_rect(parts[p], *w.bounds) if parts[p].area > 1e5 else parts[p] for p in groups[b]]
            pieces = [shapely.make_valid(q) for q in pieces]
            local.append(shapely.union_all(pieces) if len(pieces) > 1 else pieces[0])
        k = np.arange(BLOCK)
        cx, cy = np.meshgrid(k, k)
        ix = (bx[near][:, None] * BLOCK + cx.ravel()[None]).ravel().astype(np.int64)
        iy = (by[near][:, None] * BLOCK + cy.ravel()[None]).ravel().astype(np.int64)
        part = np.repeat(np.array(local, dtype=object), BLOCK * BLOCK)
        s = self.step
        hit = shapely.intersects(shapely.box(ix * s, iy * s, (ix + 1) * s, (iy + 1) * s), part)
        return ix[hit], iy[hit], part[hit]

    def find(self, ix: np.ndarray, iy: np.ndarray) -> np.ndarray:
        """칸 번호 → self.keys 안의 자리 (도로가 지나지 않으면 -1)."""
        key = _cell_key(ix, iy)
        if not len(self.keys):
            return np.full(key.shape, -1, dtype=np.int64)
        k = np.minimum(np.searchsorted(self.keys, key), len(self.keys) - 1)
        return np.where(self.keys[k] == key, k, -1)

    def is_road_cell(self, cx: np.ndarray, cy: np.ndarray) -> np.ndarray:
        """칸 중심점 배열 → 도로가 지나는 칸인지."""
        return self.find(np.floor(cx / self.step).astype(np.int64), np.floor(cy / self.step).astype(np.int64)) >= 0

    def drape(self, x: np.ndarray, y: np.ndarray, sample) -> tuple[np.ndarray, np.ndarray]:
        """끼워 넣은 뒤의 지면 높이와 법선. 도로가 지나지 않는 칸은 지형 메시의 보간(roads.drape) 그대로."""
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        z, n = drape(x, y, self.step, sample)
        k = self.find(np.floor(x / self.step).astype(np.int64), np.floor(y / self.step).astype(np.int64))
        on = np.nonzero(k >= 0)[0]
        if not len(on):
            return z, n
        a, cnt = self.start[k[on]], self.start[k[on] + 1] - self.start[k[on]]
        pt = np.repeat(np.arange(len(on)), cnt)
        first = np.concatenate([[0], np.cumsum(cnt)[:-1]])
        t = np.repeat(a, cnt) + np.arange(len(pt)) - first[pt]
        A, B, C = self.tri[t, 0], self.tri[t, 1], self.tri[t, 2]
        px, py = x[on][pt], y[on][pt]
        den = (B[:, 1] - C[:, 1]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 1] - C[:, 1])
        u = ((B[:, 1] - C[:, 1]) * (px - C[:, 0]) + (C[:, 0] - B[:, 0]) * (py - C[:, 1])) / den
        v = ((C[:, 1] - A[:, 1]) * (px - C[:, 0]) + (A[:, 0] - C[:, 0]) * (py - C[:, 1])) / den
        w = 1 - u - v
        inside = np.minimum(np.minimum(u, v), w)
        best = np.lexsort((-inside, pt))[first]  # 점마다 가장 안쪽에 드는 삼각형
        t, u, v, w = t[best], u[best], v[best], w[best]
        z[on] = u * self.tri[t, 0, 2] + v * self.tri[t, 1, 2] + w * self.tri[t, 2, 2]
        m = u[:, None] * self.nrm[t, 0] + v[:, None] * self.nrm[t, 1] + w[:, None] * self.nrm[t, 2]
        n[on] = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
        return z, n

    def merge(self, terr: Primitive | None, st: dict, crop, cx: np.ndarray, cy: np.ndarray, owned: np.ndarray,
              material: int) -> tuple[Primitive | None, dict]:
        """도로 칸을 뺀 지형 메시(terr)에 이 범위(crop)의 소유 도로 칸 삼각형을 더한다."""
        k = self.find(np.floor(cx / self.step).astype(np.int64), np.floor(cy / self.step).astype(np.int64))
        k = np.sort(k[owned & (k >= 0)])
        if not len(k):
            return terr, st
        cnt = self.start[k + 1] - self.start[k]
        first = np.concatenate([[0], np.cumsum(cnt)[:-1]])
        t = np.repeat(self.start[k] - first, cnt) + np.arange(int(cnt.sum()))
        pos, nrm = self.tri[t].reshape(-1, 3), self.nrm[t].reshape(-1, 3)
        # 같은 자리·같은 쪽(도로면 / 땅) 정점은 하나로
        ids = np.column_stack([np.round(pos * 1000), np.repeat(self.road[t], 3)]).astype(np.int64)
        _, at, inv = np.unique(ids, axis=0, return_index=True, return_inverse=True)
        pos, nrm, idx = pos[at], nrm[at], inv.reshape(-1)
        idx = idx.reshape(-1, 3)
        idx = idx[(idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 0] != idx[:, 2])].reshape(-1)
        minx, miny, maxx, maxy = crop
        uvs = np.column_stack([(pos[:, 0] - minx) / (maxx - minx), (maxy - pos[:, 1]) / (maxy - miny)])
        base = 0
        if terr is not None:
            base = len(terr.positions)
            pos, nrm = np.vstack([terr.positions, pos]), np.vstack([terr.normals, nrm])
            uvs, idx = np.vstack([terr.uvs, uvs]), np.concatenate([terr.indices, idx + base])
        z = pos[:, 2]
        return (Primitive(positions=pos, normals=nrm, indices=idx, material=material, uvs=uvs),
                {"zmin": float(z.min()), "zmax": float(z.max()), "vertices": int(len(pos)), "cells": st["cells"] + len(k)})


_OFF = 1 << 20


def _cell_key(ix, iy) -> np.ndarray:
    return ((np.asarray(ix, dtype=np.int64) + _OFF) << 21) | (np.asarray(iy, dtype=np.int64) + _OFF)
