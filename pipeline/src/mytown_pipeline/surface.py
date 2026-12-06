"""정밀도로지도 노면 (ADR-0013): 노면선표시(B2)·횡단보도(B3)·과속방지턱(C4) 출처 도형을 지형 위 얇은 메시로 만든다.

근거 자료: 브이월드 WFS로 받은 국토지리정보원 정밀도로지도.
- 노면선표시 `LT_L_B2SURFACELINEMARK` 선: type 세 자리 = 색(1 황색, 2 백색, 3 청색) · 줄 수(1 단선, 2 복선) ·
  모양(1 실선, 2 점선, 3·4 복선의 한쪽만 점선). kind 는 도로교통법 시행규칙 별표6 노면표시 번호(530 정지선 등).
- 노면표시 `LT_C_B3SURFACEMARK` 면: kind 532·533(횡단보도·고원식 횡단보도)으로 시작하는 면만 쓴다.
  화살표(537~543)는 원자료가 바깥 사각형뿐이라 모양 근거가 없어 그리지 않는다(CN-05).
- 과속방지턱 `LT_C_C4SPEEDBUMP` 면.

위치·외곽은 출처 도형 그대로다. 선 폭·점선 간격·횡단보도 줄무늬 폭·방지턱 높이와 도색은 원자료에 없어 규격의 일반값으로
가정하고(BuildParams), 쓴 값은 보고서에 남긴다. 3·4(실선+점선 복선)의 어느 쪽이 점선인지는 선 방향 기준 왼쪽(3)·
오른쪽(4)으로 가정한다.

같은 입력이면 같은 바이트 (AG-05): 원자료 순서와 좌표만으로 순서를 정한다.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import shapely

from .config import BuildParams
from .roads import MIN_PIECE_M, dashes
from .sources import Feature

COLOR = {"1": "yellow", "2": "white", "3": "blue"}
STOP_LINE = "530"
CROSSWALK_KINDS = ("532", "533")  # 횡단보도, 고원식 횡단보도


def _code(value) -> str:
    s = "" if value is None else str(value).strip()
    return s[:-2] if s.endswith(".0") else s


def _parts(geom, kind: str):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == kind and not g.is_empty]


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    n = math.hypot(v[0], v[1])
    return v / n if n > 0 else np.array([1.0, 0.0])


def _short_axis(poly) -> tuple[np.ndarray, float]:
    """면을 감싸는 최소 회전 사각형의 짧은 변 방향과 긴 변/짧은 변 비."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return np.array([1.0, 0.0]), 1.0
    c = np.asarray(r.exterior.coords)
    a, b = c[1] - c[0], c[2] - c[1]
    la, lb = math.hypot(*a), math.hypot(*b)
    short, ratio = (a, lb / la) if la <= lb else (b, la / max(lb, 1e-9))
    return _unit(short), ratio


def _band(origin, axis, other, lo: float, hi: float, reach: float):
    """origin 기준 axis 방향 [lo, hi] 사이의 띠 (other 방향으로 ±reach)."""
    o = np.asarray(origin)
    return shapely.Polygon([o + axis * lo - other * reach, o + axis * hi - other * reach,
                            o + axis * hi + other * reach, o + axis * lo + other * reach])


class RoadDirections:
    """점에서 가장 가까운 도로중심선의 방향 (차가 다니는 방향). max_m 안에 도로가 없으면 None."""

    def __init__(self, lines: list[np.ndarray], max_m: float):
        self.lines = [shapely.LineString(c) for c in lines if len(c) >= 2]
        self.tree = shapely.STRtree(self.lines) if self.lines else None
        self.max_m = max_m

    def at(self, x: float, y: float) -> np.ndarray | None:
        if self.tree is None:
            return None
        p = shapely.Point(x, y)
        idx = self.tree.query_nearest(p, max_distance=self.max_m)
        if len(idx) == 0:
            return None
        line = self.lines[int(min(idx))]  # 같은 거리면 원자료 순서가 앞인 것
        d = line.project(p)
        a = line.interpolate(max(d - 1.0, 0.0))
        b = line.interpolate(min(d + 1.0, line.length))
        v = np.array([b.x - a.x, b.y - a.y])
        return _unit(v) if math.hypot(*v) > 0 else None


class SurfaceMarks:
    """정밀도로지도 노면 도형 → MarkingMesh 조각 (좌표, 모양, 폭[, 높이 함수])."""

    def __init__(self, params: BuildParams):
        self.P = params
        self.counts: Counter = Counter()
        self.line_m: Counter = Counter()

    # ---- 노면선표시 (B2) ----------------------------------------------------------------------------------

    def coverage(self, features: list[Feature], to_local):
        """출처 차선이 있는 범위. 이 안에서는 도로중심선으로 추정한 차선을 긋지 않는다."""
        lines = [to_local(f.geom) for f in features if f.geom.geom_type in ("LineString", "MultiLineString")]
        if not lines:
            return None
        return shapely.union_all([g.buffer(self.P.source_marking_cover_m, quad_segs=2) for g in lines])

    def lines(self, features: list[Feature], to_local, exclude=None) -> list[tuple]:
        P = self.P
        if exclude is not None and exclude.is_empty:
            exclude = None
        if exclude is not None:
            shapely.prepare(exclude)
        out: list[tuple] = []
        for f in features:
            t, kind = _code(f.props.get("type")), _code(f.props.get("kind"))
            color = COLOR.get(t[:1])
            if len(t) != 3 or color is None:
                self.counts[f"lines:skipped-type:{t or '없음'}"] += 1
                continue
            width = P.stop_line_width_m if kind == STOP_LINE else P.marking_line_width_m
            double, shape = t[1] == "2", t[2]
            if double:
                d = (P.double_line_gap_m + width) / 2
                # 왼쪽(+)·오른쪽(−) 줄의 점선 여부 — 3: 왼쪽 점선, 4: 오른쪽 점선 (가정)
                sides = [(d, shape in ("2", "3")), (-d, shape in ("2", "4"))]
            else:
                sides = [(0.0, shape == "2")]
            self.counts[f"lines:kind:{kind or '없음'}"] += 1
            for base in _parts(to_local(f.geom), "LineString"):
                for offset, dashed in sides:
                    g = base if offset == 0 else shapely.offset_curve(base, offset, quad_segs=4, join_style="mitre",
                                                                      mitre_limit=2.0)
                    for part in _parts(g, "LineString"):
                        c = np.asarray(part.coords, dtype=np.float64)[:, :2]
                        if len(c) < 2:
                            continue
                        for piece in (dashes(c, P.lane_dash_m, P.lane_gap_m) if dashed else [c]):
                            geom = shapely.LineString(piece)
                            if exclude is not None and exclude.intersects(geom):
                                before = geom.length
                                geom = geom.difference(exclude)
                                self.counts["lines:overWaterRemovedM"] += round(before - geom.length)
                            for q in _parts(geom, "LineString"):
                                if q.length < MIN_PIECE_M:
                                    continue
                                out.append((np.asarray(q.coords, dtype=np.float64)[:, :2], color, width))
                                self.line_m["stop" if kind == STOP_LINE else color] += q.length
        return out

    def _traffic_axis(self, poly, directions: RoadDirections, what: str) -> np.ndarray:
        """차가 다니는 방향. 횡단보도·방지턱은 짧은 변이 진행 방향이다(폭 4~8 m·깊이 3.6 m < 도로 너비).
        정사각형에 가까우면 짧은 변을 믿을 수 없어 가장 가까운 도로중심선 방향을 쓴다."""
        short, ratio = _short_axis(poly)
        if ratio >= self.P.shape_axis_min_ratio:
            self.counts[f"{what}:direction:shape"] += 1
            return short
        c = poly.centroid
        road = directions.at(c.x, c.y)
        self.counts[f"{what}:direction:" + ("road" if road is not None else "squareShape")] += 1
        return road if road is not None else short

    # ---- 횡단보도 (B3) ------------------------------------------------------------------------------------

    def crosswalks(self, features: list[Feature], to_local, directions: RoadDirections) -> list[tuple]:
        """횡단보도 면 안에 차가 다니는 방향으로 줄무늬를 긋는다 (방향: _traffic_axis)."""
        P = self.P
        w, gap = P.crosswalk_stripe_m, P.crosswalk_gap_m
        out: list[tuple] = []
        for f in features:
            kind = _code(f.props.get("kind"))
            if not kind.startswith(CROSSWALK_KINDS):
                self.counts[f"marks:notDrawn:{kind or '없음'}"] += 1
                continue
            for poly in _parts(to_local(f.geom), "Polygon"):
                c = poly.centroid
                u = self._traffic_axis(poly, directions, "crosswalks")
                v = np.array([-u[1], u[0]])
                ring = np.asarray(poly.exterior.coords)[:, :2]
                pv, pu = ring @ v, (ring - [c.x, c.y]) @ u
                # 줄무늬 자리는 지역 원점 기준 같은 간격 — 한 횡단보도가 면 두 개로 나뉘어 있어도 줄이 이어진다
                pitch = w + gap
                k0 = math.ceil((float(pv.min()) + w / 2) / pitch - 1e-9)
                k1 = math.floor((float(pv.max()) - w / 2) / pitch + 1e-9)
                if k1 < k0:
                    self.counts["crosswalks:tooSmall"] += 1
                    continue
                self.counts["crosswalks"] += 1
                reach = float(np.abs(pu).max()) + 1.0
                base = np.array([c.x, c.y]) - v * float(np.array([c.x, c.y]) @ v)
                for k in range(k0, k1 + 1):
                    o = base + v * (k * pitch)
                    seg = shapely.LineString([o - u * reach, o + u * reach]).intersection(poly)
                    for q in _parts(seg, "LineString"):
                        if q.length >= MIN_PIECE_M:
                            out.append((np.asarray(q.coords, dtype=np.float64)[:, :2], "white", w))
                            self.line_m["crosswalkStripes"] += q.length
        return out

    # ---- 과속방지턱 (C4) ----------------------------------------------------------------------------------

    def bumps(self, features: list[Feature], to_local, directions: RoadDirections) -> list[tuple]:
        """방지턱 면을 진행 방향으로 둥글게(높이 H·sin) 솟은 황색·백색 사선 띠로 채운다. 띠는 방지턱 외곽으로 잘린 면이다."""
        P = self.P
        band, height = P.speed_bump_band_m, P.speed_bump_height_m
        out: list[tuple] = []
        for f in features:
            for poly in _parts(to_local(f.geom), "Polygon"):
                c = poly.centroid
                u = self._traffic_axis(poly, directions, "bumps")
                self.counts["bumps"] += 1
                origin = np.array([c.x, c.y])
                ring = np.asarray(poly.exterior.coords)[:, :2] - origin
                pu = ring @ u
                u0, depth = float(pu.min()), max(float(pu.max() - pu.min()), 1e-6)

                def profile(xy, origin=origin, u=u, u0=u0, depth=depth):
                    t = np.clip(((xy - origin) @ u - u0) / depth, 0.0, 1.0)
                    return height * np.sin(np.pi * t)

                v = np.array([-u[1], u[0]])
                d = _unit(u + v)  # 45° 사선
                nrm = np.array([-d[1], d[0]])
                pn = ring @ nrm
                reach = float(np.abs(ring).max()) * 2 + 1.0
                lo, hi = float(pn.min()), float(pn.max())
                n_slices = max(1, math.ceil(depth / P.speed_bump_slice_m))
                for k in range(int(math.ceil((hi - lo) / band))):
                    stripe = _band(origin, nrm, d, lo + k * band, lo + (k + 1) * band, reach).intersection(poly)
                    if stripe.is_empty:
                        continue
                    style = "yellow" if k % 2 == 0 else "white"
                    # 진행 방향으로 잘게 잘라 둥근 높이를 정점에 싣는다 (면을 띠로 칠하면 끝이 톱니가 된다)
                    for j in range(n_slices):
                        a, b = u0 + depth * j / n_slices, u0 + depth * (j + 1) / n_slices
                        cell = stripe.intersection(_band(origin, u, v, a, b, reach))
                        for q in _parts(cell, "Polygon"):
                            if q.area > 1e-4:
                                out.append((q, style, None, profile))
        return out

    def report(self, layers: dict[str, str]) -> dict:
        P = self.P
        return {
            "basis": "source",
            "layers": dict(sorted(layers.items())),
            "counts": dict(sorted(self.counts.items())),
            "lineLengthM": {k: round(v, 1) for k, v in sorted(self.line_m.items())},
            "assumed": {
                "lineWidthM": P.marking_line_width_m, "stopLineWidthM": P.stop_line_width_m,
                "doubleLineGapM": P.double_line_gap_m, "dashM": [P.lane_dash_m, P.lane_gap_m],
                "crosswalkStripeM": [P.crosswalk_stripe_m, P.crosswalk_gap_m],
                "speedBumpHeightM": P.speed_bump_height_m, "speedBumpBandM": P.speed_bump_band_m,
                "speedBumpSliceM": P.speed_bump_slice_m,
                "sourceCoverM": P.source_marking_cover_m, "roadDirectionMaxM": P.road_direction_max_m,
                "shapeAxisMinRatio": P.shape_axis_min_ratio,
                "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)",
            },
        }
