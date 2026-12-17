"""도로 노면 (ADR-0011): 차도·길가 면을 나누고, 차선을 추정해 지형 위의 얇은 메시로 만든다.

근거 자료: 수치지형도 도로중심선(브이월드 `LT_L_N3A0020000`)의 차로수(RDLN), 도로폭(RVWD), 분리대 유무(DVYN),
일방통행(ONSD), 포장재질(PVQT). 코드의 뜻은 국토지리정보원 연속수치지형도 데이터 설명서(DB설계서 5.1.1)의
도로중심선 항목을 따른다.

- 도로폭은 보도를 포함한 실폭으로 본다 (구미동 2차로 도로 6~19.5 m, 4차로 15.6~30 m). 그래서
  차도 폭 = 차로수 × 차로 폭(+ 분리대)으로 정하고, 도로폭과의 차이는 길가(보도·길어깨)로 칠한다.
- 차로 폭·분리대 폭·차선 규격은 BuildParams 의 가정값이다.
- 차선 위치·모양은 모두 계산으로 정한 값이다 → basis "estimated" (CN-05, AG-06). 정밀도로지도
  노면선표시(B2)를 받으면 그 도형으로 바꾼다.

차선을 긋지 않는 경우 (근거가 모자람): 비포장, 차로수 정보 없음, 1차로, 홀수 차로의 양방향 도로(방향별
차로 배분을 알 수 없음), 차도가 좁은 도로의 중앙선. 정지선·화살표·횡단보도는 위치 근거가 없어 만들지 않는다.

같은 입력이면 같은 바이트 (AG-05): 원자료 순서와 좌표만으로 순서를 정한다.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np
import shapely

from .config import BuildParams
from .gltf import Primitive
from .linear import ROAD_WIDTH
from .sources import Feature, FieldPick

LANES = ("rdln",)
DIVIDED = ("dvyn",)
ONEWAY = ("onsd",)
PAVING = ("pvqt",)

UNPAVED = {"RDQ005"}  # 비포장
DIVIDED_YES = {"CSU001"}  # 분리대 있음
ONEWAY_YES = {"ITH001"}  # 일방통행

# 노면표시 색 (RGBA). 화면 표현용 대표색이다.
STYLE_COLOR = {
    "yellow": (236, 176, 30, 255),  # 중앙선
    "white_dash": (242, 242, 236, 255),  # 차선
    "white": (242, 242, 236, 255),  # 정밀도로지도 백색 선·횡단보도
    "blue": (40, 110, 200, 255),  # 버스전용차로
}

PARTNER_MAX_DEG = 40.0  # 교차점에서 이 각도 안으로 이어지는 도로는 같은 도로가 계속되는 것으로 본다
MIN_PIECE_M = 0.3
ROADBED_PIECE_M = 2.0  # 끼워 넣은 도로면(ADR-0033) 위에서 노면표시를 끊는 길이


@dataclass
class Road:
    idx: int
    coords: np.ndarray  # (n, 2) 지역 좌표
    lanes: int
    width: float
    paved: bool
    divided: bool
    oneway: bool
    carriage: float = 0.0  # 차도 폭
    median: float = 0.0
    lines: tuple = ()  # ((중심선에서 왼쪽으로 띄운 거리 m, 모양), ...)
    skip: str | None = None


def lane_layout(r: Road, P: BuildParams) -> None:
    """차로수·도로폭·분리대·일방통행으로 차도 폭과 차선 위치를 정한다."""
    if not r.paved:
        r.carriage, r.skip = 0.0, "unpaved"
        return
    if r.lanes <= 0:
        r.carriage, r.skip = r.width, "no-lanes"
        return
    w = P.arterial_lane_width_m if (r.lanes >= P.arterial_min_lanes or r.divided) else P.lane_width_m
    m = P.median_width_m if (r.divided and not r.oneway) else 0.0
    need = r.lanes * w + m
    if need > r.width:  # 도로폭 안에 맞춘다
        w, m = w * r.width / need, m * r.width / need
    r.carriage, r.median = r.lanes * w + m, m
    lines: list[tuple[float, str]] = []
    if r.oneway:
        if r.lanes < 2:
            r.skip = "one-lane"
        lines += [((k - r.lanes / 2) * w, "white_dash") for k in range(1, r.lanes)]
    elif r.lanes % 2:
        r.skip = "one-lane" if r.lanes == 1 else "odd-lanes"
    else:
        half = r.lanes // 2
        if not r.divided:
            if r.carriage >= P.centerline_min_carriageway_m:
                if half >= 2:
                    d = (P.double_line_gap_m + P.marking_line_width_m) / 2
                    lines += [(d, "yellow"), (-d, "yellow")]
                else:
                    lines.append((0.0, "yellow"))
            elif half == 1:
                r.skip = "narrow"
        for k in range(1, half):
            off = m / 2 + k * w
            lines += [(off, "white_dash"), (-off, "white_dash")]
    r.lines = tuple(sorted((round(o, 6), s) for o, s in lines))


def _key(p) -> tuple[int, int]:
    return int(round(float(p[0]) * 100)), int(round(float(p[1]) * 100))


def _away(coords: np.ndarray, reach: float = 3.0) -> np.ndarray:
    """coords[0] 에서 선을 따라 나가는 방향 (단위 벡터)."""
    d = coords[1:] - coords[0]
    dist = np.hypot(d[:, 0], d[:, 1])
    far = np.nonzero(dist >= reach)[0]
    i = int(far[0]) if far.size else int(np.argmax(dist))
    return d[i] / dist[i] if dist[i] > 0 else np.zeros(2)


def dashes(coords: np.ndarray, on: float, off: float) -> list[np.ndarray]:
    seg = np.hypot(*np.diff(coords, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(s[-1])
    out = []
    for a in np.arange(0.0, total, on + off):
        b = min(a + on, total)
        if b - a < MIN_PIECE_M:
            continue
        inner = (s > a) & (s < b)
        pts = [np.array([np.interp(a, s, coords[:, 0]), np.interp(a, s, coords[:, 1])]), *coords[inner],
               np.array([np.interp(b, s, coords[:, 0]), np.interp(b, s, coords[:, 1])])]
        out.append(np.vstack(pts))
    return out


class RoadModel:
    """도로중심선 → 차도·길가·분리대·비포장 면과 차선 조각."""

    def __init__(self, params: BuildParams):
        self.P = params
        self.roads: list[Road] = []
        self.polygons: list = []  # 면으로 받은 도로 (차도로 본다)
        self.pick = {"lanes": FieldPick(LANES), "width": FieldPick(ROAD_WIDTH), "divided": FieldPick(DIVIDED),
                     "oneway": FieldPick(ONEWAY), "paving": FieldPick(PAVING)}
        self.counts: Counter = Counter()
        self.line_m: Counter = Counter()

    def _num(self, name: str, props: dict) -> float:
        try:
            v = float(self.pick[name].get(props))
        except (TypeError, ValueError):
            return 0.0
        return v if math.isfinite(v) else 0.0

    def read(self, features: list[Feature], to_local) -> "RoadModel":
        for f in features:
            g = to_local(f.geom)
            if g.geom_type in ("Polygon", "MultiPolygon"):
                self.polygons.append(g)
                continue
            props = f.props
            lanes = int(round(self._num("lanes", props)))
            width = self._num("width", props)
            if width <= 0:
                width = self.P.default_road_width_m
            paving = str(self.pick["paving"].get(props) or "")
            divided = str(self.pick["divided"].get(props) or "") in DIVIDED_YES
            oneway = str(self.pick["oneway"].get(props) or "") in ONEWAY_YES
            for part in getattr(g, "geoms", [g]):
                if part.geom_type != "LineString" or part.length <= 0:
                    continue
                coords = np.asarray(part.coords, dtype=np.float64)[:, :2]
                r = Road(len(self.roads), coords, lanes, width, paving not in UNPAVED, divided, oneway)
                lane_layout(r, self.P)
                self.roads.append(r)
                self.counts["segments"] += 1
                self.counts["skip:" + r.skip if r.skip else "marked"] += 1
                if r.divided:
                    self.counts["divided"] += 1
                if r.oneway:
                    self.counts["oneway"] += 1
        return self

    # ---- 면 -------------------------------------------------------------------------------------------
    def surfaces(self) -> dict:
        """carriageway(포장 차도), median(분리대), unpaved(비포장 도로) — 지역 좌표 도형."""

        def buf(items):
            parts = [shapely.LineString(c).buffer(w / 2.0, quad_segs=4, join_style="round") for c, w in items if w > 0]
            return shapely.union_all(parts).buffer(0) if parts else shapely.GeometryCollection()

        carriage = buf([(r.coords, r.carriage) for r in self.roads if r.paved])
        if self.polygons:
            carriage = shapely.union_all([carriage, *self.polygons]).buffer(0)
        return {
            "carriageway": carriage,
            "median": buf([(r.coords, r.median) for r in self.roads if r.paved and r.median > 0]),
            "unpaved": buf([(r.coords, r.width) for r in self.roads if not r.paved]),
        }

    # ---- 차선 -----------------------------------------------------------------------------------------
    def _junction_discs(self) -> dict[int, list]:
        """도로마다 끝점 교차로에서 비울 원. 같은 도로가 이어지는 쪽(짝)과 1차로 골목은 비우지 않는다."""
        ends = defaultdict(list)
        for r in self.roads:
            ends[_key(r.coords[0])].append((r.idx, 0))
            ends[_key(r.coords[-1])].append((r.idx, 1))
        discs: dict[int, list] = defaultdict(list)
        for r in self.roads:
            if not r.lines:
                continue
            for end in (0, 1):
                node = _key(r.coords[0] if end == 0 else r.coords[-1])
                inc = [(i, e) for i, e in ends[node] if i != r.idx]
                if len(inc) < 2:
                    continue
                here = r.coords if end == 0 else r.coords[::-1]
                d_r = _away(here)
                partner, best = None, math.radians(PARTNER_MAX_DEG)
                for i, e in inc:
                    o = self.roads[i].coords if e == 0 else self.roads[i].coords[::-1]
                    cos = float(np.clip(np.dot(d_r, -_away(o)), -1.0, 1.0))
                    ang = math.acos(cos)
                    if ang < best:
                        partner, best = i, ang
                widths = [self.roads[i].width for i, _ in inc
                          if i != partner and self.roads[i].paved and self.roads[i].lanes >= 2]
                if widths:
                    rad = max(widths) / 2.0 + self.P.junction_margin_m
                    discs[r.idx].append(shapely.Point(here[0]).buffer(rad, quad_segs=8))
                    self.counts["junctionGaps"] += 1
        return discs

    def markings(self, exclude=None, covered=None) -> list[tuple[np.ndarray, str]]:
        """차선 조각 [(좌표 (n,2), 모양)]. 같은 배치로 이어지는 도로는 한 줄로 이어 점선 위상이 끊기지 않게 한다.

        exclude: 긋지 않을 면 (하천). 교량 자료가 없어 상판 높이를 모르므로 물 위에는 긋지 않는다.
        covered: 정밀도로지도 차선(출처)이 있는 범위. 그 안에서는 추정 차선을 긋지 않는다 (ADR-0013).
        """
        P = self.P
        discs = self._junction_discs()
        if exclude is not None and exclude.is_empty:
            exclude = None
        if exclude is not None:
            shapely.prepare(exclude)
        if covered is not None and covered.is_empty:
            covered = None
        if covered is not None:
            shapely.prepare(covered)
        groups: dict[tuple, list[Road]] = defaultdict(list)
        for r in self.roads:
            if r.lines:
                groups[r.lines].append(r)
        out: list[tuple[np.ndarray, str]] = []
        for lines in sorted(groups):
            for chain, members in _chains(groups[lines]):
                cut = [d for m in members for d in discs.get(m, [])]
                clip = shapely.union_all(cut) if cut else None
                base = shapely.LineString(chain)
                for offset, style in lines:
                    g = base if offset == 0 else shapely.offset_curve(base, offset, quad_segs=4, join_style="mitre",
                                                                      mitre_limit=2.0)
                    for part in getattr(g, "geoms", [g]):
                        if part.is_empty or part.geom_type != "LineString" or len(part.coords) < 2:
                            continue
                        c = np.asarray(part.coords, dtype=np.float64)[:, :2]
                        pieces = dashes(c, P.lane_dash_m, P.lane_gap_m) if style == "white_dash" else [c]
                        for piece in pieces:
                            geom = shapely.LineString(piece)
                            if clip is not None:
                                geom = geom.difference(clip)
                            if exclude is not None and exclude.intersects(geom):
                                before = geom.length
                                geom = geom.difference(exclude)
                                self.counts["overWaterRemovedM"] += round(before - geom.length)
                            if covered is not None and covered.intersects(geom):
                                before = geom.length
                                geom = geom.difference(covered)
                                self.counts["coveredBySourceM"] += round(before - geom.length)
                            for q in getattr(geom, "geoms", [geom]):
                                if q.is_empty or q.geom_type != "LineString" or q.length < MIN_PIECE_M:
                                    continue
                                out.append((np.asarray(q.coords, dtype=np.float64)[:, :2], style))
                                self.line_m[style] += q.length
        return out

    def report(self) -> dict:
        P = self.P
        return {
            "basis": "estimated",
            "fields": {k: p.chosen for k, p in sorted(self.pick.items())},
            "counts": dict(sorted(self.counts.items())),
            "lineLengthM": {k: round(v, 1) for k, v in sorted(self.line_m.items())},
            "assumed": {
                "laneWidthM": P.lane_width_m, "arterialLaneWidthM": P.arterial_lane_width_m,
                "arterialMinLanes": P.arterial_min_lanes, "medianWidthM": P.median_width_m,
                "centerlineMinCarriagewayM": P.centerline_min_carriageway_m, "lineWidthM": P.marking_line_width_m,
                "dashM": [P.lane_dash_m, P.lane_gap_m], "junctionMarginM": P.junction_margin_m,
            },
        }


def _chains(roads: list[Road]) -> list[tuple[np.ndarray, list[int]]]:
    """같은 배치의 도로를 두 개만 만나는 점에서 이어 붙인다 (원자료 순서로 시작, 결과가 정해져 있음)."""
    ends = defaultdict(list)
    for k, r in enumerate(roads):
        ends[_key(r.coords[0])].append((k, 0))
        ends[_key(r.coords[-1])].append((k, 1))
    used = [False] * len(roads)
    out = []
    for k, r in enumerate(roads):
        if used[k]:
            continue
        used[k] = True
        chain, members = r.coords, [r.idx]
        while True:  # 뒤로
            node = ends[_key(chain[-1])]
            cand = [(m, e) for m, e in node if not used[m]]
            if len(node) != 2 or len(cand) != 1:
                break
            m, e = cand[0]
            used[m] = True
            c = roads[m].coords if e == 0 else roads[m].coords[::-1]
            chain = np.vstack([chain, c[1:]])
            members.append(roads[m].idx)
        while True:  # 앞으로
            node = ends[_key(chain[0])]
            cand = [(m, e) for m, e in node if not used[m]]
            if len(node) != 2 or len(cand) != 1:
                break
            m, e = cand[0]
            used[m] = True
            c = roads[m].coords if e == 1 else roads[m].coords[::-1]
            chain = np.vstack([c[:-1], chain])
            members.insert(0, roads[m].idx)
        out.append((chain, members))
    return out


# ---- 지형 위 메시 -------------------------------------------------------------------------------------------

def split_at_grid(coords: np.ndarray, step: float) -> np.ndarray:
    """지형 삼각형 경계(x = k·step, y = k·step, x − y = k·step)에서 선을 끊는다 → 조각마다 한 삼각형 안."""
    out = [coords[:1]]
    for a, b in zip(coords[:-1], coords[1:]):
        ts = []
        for u0, u1 in ((a[0], b[0]), (a[1], b[1]), (a[0] - a[1], b[0] - b[1])):
            if u1 == u0:
                continue
            lo, hi = (u0, u1) if u0 < u1 else (u1, u0)
            k = np.arange(math.floor(lo / step) + 1, math.ceil(hi / step))
            if k.size:
                ts.append((k * step - u0) / (u1 - u0))
        if ts:
            t = np.unique(np.concatenate(ts))
            t = t[(t > 1e-9) & (t < 1 - 1e-9)]
            if t.size:
                out.append(a + t[:, None] * (b - a))
        out.append(b[None])
    p = np.vstack(out)
    keep = np.concatenate([[True], np.hypot(*np.diff(p, axis=0).T) > 1e-6])
    return p[keep]


def subdivide(p: np.ndarray, max_len: float) -> np.ndarray:
    """이은 점 사이가 max_len 을 넘지 않게 고르게 끊는다."""
    seg = np.hypot(*np.diff(p, axis=0).T)
    n = np.maximum(np.ceil(seg / max_len - 1e-9).astype(np.int64), 1)
    if (n == 1).all():
        return p
    k = np.repeat(np.arange(len(n)), n)
    t = (np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)) / n[k]
    return np.vstack([p[k] + t[:, None] * (p[k + 1] - p[k]), p[-1:]])


def _strip(p: np.ndarray, hw: float) -> tuple[np.ndarray, np.ndarray]:
    d = np.diff(p, axis=0)
    d /= np.hypot(d[:, 0], d[:, 1])[:, None]
    perp = np.column_stack([-d[:, 1], d[:, 0]])
    v = np.empty_like(p)
    v[0], v[-1] = perp[0], perp[-1]
    if len(p) > 2:
        m = perp[:-1] + perp[1:]
        n = np.hypot(m[:, 0], m[:, 1])
        m = np.where(n[:, None] > 1e-9, m / np.maximum(n, 1e-9)[:, None], perp[1:])
        cos = np.maximum((m * perp[1:]).sum(axis=1), 0.5)
        v[1:-1] = m / cos[:, None]
    return p + v * hw, p - v * hw


def _triangles(poly) -> np.ndarray:
    """면 → 반시계 방향 삼각형 (T, 3, 2). 원자료 순서·좌표만으로 정해진다."""
    out = []
    for t in shapely.get_parts(shapely.constrained_delaunay_triangles(poly)):
        c = np.asarray(t.exterior.coords, dtype=np.float64)[:3, :2]
        area2 = (c[1, 0] - c[0, 0]) * (c[2, 1] - c[0, 1]) - (c[2, 0] - c[0, 0]) * (c[1, 1] - c[0, 1])
        if abs(area2) < 1e-10:
            continue
        out.append(c if area2 > 0 else c[::-1])
    return np.asarray(out).reshape(-1, 3, 2)


_OFF = 1 << 20


def drape(x: np.ndarray, y: np.ndarray, step: float, sample) -> tuple[np.ndarray, np.ndarray]:
    """지형 메시(terrain.py)와 같은 삼각형·같은 정점 표고로 높이와 법선을 보간한다.

    sample(x, y): 지역 좌표의 표고 (결측은 NaN). 반환: z (V,), 법선 (V, 3) — 결측이면 NaN.
    """
    ix = np.floor(x / step).astype(np.int64)
    iy = np.floor(y / step).astype(np.int64)
    fx, fy = x / step - ix, y / step - iy
    di = np.arange(-1, 3)
    keys = ((ix[:, None, None] + di[None, :, None] + _OFF) << 21) | (iy[:, None, None] + di[None, None, :] + _OFF)
    uk = np.unique(keys)
    ux, uy = (uk >> 21) - _OFF, (uk & ((1 << 21) - 1)) - _OFF
    uz = np.asarray(sample(ux * step, uy * step), dtype=np.float64)

    def z_at(i, j):
        return uz[np.searchsorted(uk, ((i + _OFF) << 21) | (j + _OFF))]

    def n_at(i, j):
        gx = (z_at(i + 1, j) - z_at(i - 1, j)) / (2 * step)
        gy = (z_at(i, j + 1) - z_at(i, j - 1)) / (2 * step)
        n = np.column_stack([-gx, -gy, np.ones_like(gx)])
        return n / np.linalg.norm(n, axis=1, keepdims=True)

    upper = fx >= fy  # 삼각형 (a, b, c), 아니면 (a, c, d)
    wa = np.where(upper, 1 - fx, 1 - fy)
    wb = np.where(upper, fx - fy, 0.0)
    wc = np.where(upper, fy, fx)
    wd = np.where(upper, 0.0, fy - fx)
    corners = ((ix, iy, wa), (ix + 1, iy, wb), (ix + 1, iy + 1, wc), (ix, iy + 1, wd))
    z = sum(w * z_at(i, j) for i, j, w in corners)
    n = sum(w[:, None] * n_at(i, j) for i, j, w in corners)
    n = n / np.linalg.norm(n, axis=1, keepdims=True)
    return z, n


class MarkingMesh:
    """차선 조각 → 지형 메시에 붙인 얇은 띠. 띠의 사각형은 한 지형 칸 안에 있으므로 칸 소유 규칙을 그대로 쓴다.

    조각: (좌표 (n,2), 모양) 또는 (좌표, 모양, 폭 m) 또는 (좌표, 모양, 폭, 높이 함수). 높이 함수는 정점 xy (V,2)를 받아
    지형 위로 더 올릴 높이 (V,)를 준다 (과속방지턱). 좌표 대신 작은 면(shapely Polygon)을 주면 삼각형으로 나눠 채운다
    (폭은 쓰지 않는다). 면은 지형 칸보다 충분히 작아야 한다 — 칸 경계에서 끊지 않는다.
    """

    def __init__(self, pieces: list[tuple], params: BuildParams, sample, bed=None):
        """bed: 도로면을 끼워 넣은 칸의 삼각형 (roadbed.RoadbedMesh, ADR-0033). 있으면 그 위에 붙인다."""
        P = params
        step = P.terrain_step_m
        self.step = step
        xy, col, quads, mids, extra = [], [], [], [], []
        n = 0
        for piece in pieces:
            coords, style = piece[0], piece[1]
            width = piece[2] if len(piece) > 2 and piece[2] else P.marking_line_width_m
            profile = piece[3] if len(piece) > 3 else None
            if isinstance(coords, shapely.Polygon):
                tri = _triangles(coords)
                if not len(tri):
                    continue
                v = tri.reshape(-1, 2)
                xy.append(v)
                extra.append(np.asarray(profile(v), dtype=np.float64) if profile is not None else np.zeros(len(v)))
                col.append(np.tile(np.array(STYLE_COLOR[style], dtype=np.uint8), (len(v), 1)))
                k = n + 3 * np.arange(len(tri))
                quads.append(np.column_stack([k, k + 1, k + 2, k + 2]))  # 삼각형: 넷째 정점이 셋째와 같음
                mids.append(tri.mean(axis=1))
                n += len(v)
                continue
            p = split_at_grid(coords, step)
            if bed is not None and len(p) > 1:  # 도로면 삼각형은 격자와 달라 촘촘히 끊어 높이를 맞춘다
                p = subdivide(p, ROADBED_PIECE_M)
            if len(p) < 2:
                continue
            left, right = _strip(p, width / 2.0)
            m = len(p)
            v = np.empty((2 * m, 2))
            v[0::2], v[1::2] = left, right  # L0, R0, L1, R1, ...
            xy.append(v)
            extra.append(np.asarray(profile(v), dtype=np.float64) if profile is not None else np.zeros(2 * m))
            col.append(np.tile(np.array(STYLE_COLOR[style], dtype=np.uint8), (2 * m, 1)))
            i = np.arange(m - 1)
            li, ri = n + 2 * i, n + 2 * i + 1
            quads.append(np.column_stack([ri, ri + 2, li + 2, li]))
            mids.append((p[:-1] + p[1:]) / 2)
            n += 2 * m
        if not xy:
            self.positions = np.zeros((0, 3))
            self.normals = np.zeros((0, 3))
            self.colors = np.zeros((0, 4), dtype=np.uint8)
            self.quads = np.zeros((0, 4), dtype=np.int64)
            self.mids = np.zeros((0, 2))
            return
        xy = np.vstack(xy)
        z, normals = drape(xy[:, 0], xy[:, 1], step, sample) if bed is None else bed.drape(xy[:, 0], xy[:, 1], sample)
        quads = np.vstack(quads)
        mids = np.vstack(mids)
        ok = np.isfinite(z[quads]).all(axis=1)
        self.positions = np.column_stack([xy, np.nan_to_num(z) + P.marking_lift_m + np.concatenate(extra)])
        bad = ~np.isfinite(normals).all(axis=1)
        self.normals = np.where(bad[:, None], np.array([0.0, 0.0, 1.0]), normals)
        self.colors = np.vstack(col)
        self.quads = quads[ok]
        self.mids = mids[ok]

    def cell_centers(self) -> tuple[np.ndarray, np.ndarray]:
        if not len(self.mids):
            return np.zeros(0), np.zeros(0)
        c = (np.floor(self.mids / self.step) + 0.5) * self.step
        return c[:, 0], c[:, 1]

    def tile_of(self, tile_size: float, origin: tuple[float, float]) -> np.ndarray:
        """사각형마다 전역 타일 번호 (i, j)."""
        if not len(self.mids):
            return np.zeros((0, 2), dtype=np.int64)
        return np.floor((self.mids + np.asarray(origin)) / tile_size).astype(np.int64)

    def primitive(self, select: np.ndarray, material: int) -> Primitive | None:
        q = self.quads[select]
        if not len(q):
            return None
        tris = np.column_stack([q[:, 0], q[:, 1], q[:, 2], q[:, 0], q[:, 2], q[:, 3]]).reshape(-1, 3)
        tris = tris[(tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 0] != tris[:, 2])].reshape(-1)
        used = np.unique(tris)
        remap = np.full(len(self.positions), -1, dtype=np.int64)
        remap[used] = np.arange(used.size)
        return Primitive(positions=self.positions[used], normals=self.normals[used], indices=remap[tris],
                         material=material, colors=self.colors[used])
