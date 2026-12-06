"""지하 도로 (ADR-0015): 터널·지하차도 안의 도로 자료는 밖에서 보이지 않으므로 지면에 그리지 않는다.

근거: 정밀도로지도 주행경로링크(A2 `LT_L_A2LINK`)·차도구간(A3 `LT_C_A3DRIVEWAYSECTION`)의 도로 유형(roadtype).
코드표를 확인하지 못해 성남시 자료의 높이값을 지형(등고선 DEM)과 비교해 뜻을 정했다 (링크 중앙값):
1 일반 −0.8 m, 2 −12.6 m → 터널, 3 +4.2 m → 교량, 4 −9.7 m → 지하차도, 5 +2.9 m → 고가.

- 노면선표시(B2): 이어진 링크가 모두 지하 링크인 선은 긋지 않는다. 추정 차선을 막는 '출처 차선 범위'(ADR-0013)는
  지하 선까지 넣어 계산한다 — 지하 구간에 추정 차선이 대신 그려지지 않게.
- 노면표시(B3)·과속방지턱(C4)·신호등(C1): 링크가 지하 링크면 그리지 않는다.
- 차도구간(A3): 유형 2·4 면은 칠하지 않는다.
- 도로중심선(수치지형도, 지하 여부 속성 없음): 터널 범위 안에서 터널과 나란한 부분만 지운다. 터널 위를 가로지르는
  길은 남긴다. 지하차도 위는 대개 지상 도로라 겹친 중심선이 지상 도로인지 알 수 없으므로 그대로 둔다.

터널 범위: 터널 링크 선(차로 가운데)과 터널 차도구간 면을 합쳐, 쌍굴 사이 틈을 메우고(닫힘 연산) 조금 넓힌 면.
같은 입력이면 같은 결과 (AG-05): 원자료 순서와 좌표만 쓴다.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import shapely

from .sources import Feature

KINDS = {"2": "tunnel", "4": "underpass"}  # 정밀도로지도 roadtype → 지하 구조 (높이값으로 확인, 코드표 확인 전)
LINK_HALF_WIDTH_M = 2.0  # 링크(차로 가운데 선)를 차로 면으로 넓히는 폭
TUNNEL_GAP_FILL_M = 25.0  # 쌍굴 사이 틈을 이 폭의 두 배까지 메운다
TUNNEL_MARGIN_M = 3.0
PARALLEL_MAX_DEG = 30.0  # 터널 링크와 이 각도 안이면 터널 안 도로로 본다


def _code(value) -> str:
    s = "" if value is None else str(value).strip()
    return s[:-2] if s.endswith(".0") else s


def _parts(geom, kind: str):
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == kind and not g.is_empty]


def _spine(poly):
    """면을 감싸는 최소 회전 사각형의 긴 축 선분."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return None
    c = np.asarray(r.exterior.coords)[:, :2]
    a, b = c[1] - c[0], c[2] - c[1]
    axis = a if math.hypot(*a) >= math.hypot(*b) else b
    if math.hypot(*axis) <= 0:
        return None
    mid = np.asarray(r.centroid.coords[0])[:2]
    return shapely.LineString([mid - axis / 2, mid + axis / 2])


def _ids(props: dict, names: tuple[str, ...]) -> list[str]:
    out = []
    for n in names:
        v = props.get(n)
        s = "" if v is None else str(v).strip()
        if s and s.lower() != "none":
            out.append(s)
    return out


class Underground:
    """지하 링크 목록과 터널 범위. filter_* 는 지하 것을 뺀 새 목록을 돌려주고 뺀 수를 센다. 좌표는 EPSG:5179."""

    def __init__(self, links: list[Feature], sections: list[Feature]):
        self.counts: Counter = Counter()
        self.links: dict[str, str] = {}
        tunnel_lines = []
        for f in links:
            kind = KINDS.get(_code(f.props.get("roadtype")))
            lid = str(f.props.get("id") or "").strip()
            if not kind or not lid or lid in self.links:
                continue
            self.links[lid] = kind
            self.counts[f"links:{kind}"] += 1
            tunnel_lines += _parts(shapely.force_2d(f.geom), "LineString") if kind == "tunnel" else []
        tunnel_polys = [shapely.force_2d(f.geom) for f in sections if KINDS.get(_code(f.props.get("roadtype"))) == "tunnel"]
        # 방향 기준: 터널 링크. 이 동 자료에 링크 없이 차도구간 면만 있는 터널은 면의 긴 축을 쓴다
        self.tunnel_lines = tunnel_lines + [s for g in tunnel_polys for p in _parts(g, "Polygon")
                                            if (s := _spine(p)) is not None]
        self.tunnel_tree = shapely.STRtree(self.tunnel_lines) if self.tunnel_lines else None
        area = None
        if tunnel_lines or tunnel_polys:
            base = shapely.union_all([g.buffer(LINK_HALF_WIDTH_M, cap_style="flat") for g in tunnel_lines] + tunnel_polys)
            closed = base.buffer(TUNNEL_GAP_FILL_M, quad_segs=4).buffer(-TUNNEL_GAP_FILL_M, quad_segs=4)
            area = shapely.union_all([base, closed]).buffer(TUNNEL_MARGIN_M, quad_segs=4)
            shapely.prepare(area)
        self.tunnel_area = area

    def __bool__(self) -> bool:
        return bool(self.links)

    def _linked(self, f: Feature, names: tuple[str, ...]) -> bool:
        ids = _ids(f.props, names)
        return bool(ids) and all(i in self.links for i in ids)

    def filter_linked(self, features: list[Feature], what: str, names: tuple[str, ...] = ("linkid",)) -> list[Feature]:
        """이어진 링크(names)가 모두 지하 링크인 것을 뺀다."""
        if not self.links:
            return features
        out = []
        for f in features:
            if self._linked(f, names):
                self.counts[f"{what}:removed"] += 1
            else:
                out.append(f)
        return out

    def filter_sections(self, features: list[Feature]) -> list[Feature]:
        out = []
        for f in features:
            kind = KINDS.get(_code(f.props.get("roadtype")))
            if kind:
                self.counts[f"carriageway:{kind}:removed"] += 1
            else:
                out.append(f)
        return out

    def _parallel(self, piece) -> bool:
        if self.tunnel_tree is None:
            return False
        c = np.asarray(piece.coords)
        d = c[-1] - c[0]
        n = math.hypot(d[0], d[1])
        if n <= 0:
            return False
        mid = piece.interpolate(0.5, normalized=True)
        line = self.tunnel_lines[int(min(self.tunnel_tree.query_nearest(mid)))]
        s = line.project(mid)
        a, b = line.interpolate(max(s - 2.0, 0.0)), line.interpolate(min(s + 2.0, line.length))
        t = np.array([b.x - a.x, b.y - a.y])
        m = math.hypot(t[0], t[1])
        if m <= 0:
            return False
        return abs(float(d @ t)) / (n * m) >= math.cos(math.radians(PARALLEL_MAX_DEG))

    def clip_centerlines(self, features: list[Feature]) -> list[Feature]:
        """터널 범위 안에서 터널과 나란한 도로중심선 부분을 지운다. 다 지워진 선은 뺀다."""
        area = self.tunnel_area
        if area is None:
            return features
        out = []
        for f in features:
            g = f.geom
            if g.geom_type not in ("LineString", "MultiLineString") or not area.intersects(g):
                out.append(f)
                continue
            inside = _parts(g.intersection(area), "LineString")
            keep = [p for p in inside if not self._parallel(p)]
            removed = sum(p.length for p in inside) - sum(p.length for p in keep)
            if removed <= 0:
                out.append(f)
                continue
            self.counts["centerlines:tunnelRemovedM"] += round(removed)
            rest = [p for p in _parts(g.difference(area), "LineString") + keep if p.length > 0.01]
            if not rest:
                self.counts["centerlines:removed"] += 1
                continue
            self.counts["centerlines:clipped"] += 1
            merged = shapely.line_merge(shapely.MultiLineString(rest))
            out.append(Feature(geom=merged, props=f.props))
        return out

    def report(self) -> dict:
        return {
            "basis": "source",
            "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015)",
            "counts": dict(sorted(self.counts.items())),
            "assumed": {"linkHalfWidthM": LINK_HALF_WIDTH_M, "tunnelGapFillM": TUNNEL_GAP_FILL_M,
                        "tunnelMarginM": TUNNEL_MARGIN_M, "parallelMaxDeg": PARALLEL_MAX_DEG},
        }
