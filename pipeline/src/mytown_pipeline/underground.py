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
- 터널에서 벗어난 중심선 (ADR-0022): 수치지형도 중심선이 터널 링크에서 수십 m 벗어나 터널 범위 밖에 남으면 산 위에
  도로가 그려진다. 터널 범위에서 지운 선에 이어지고, 터널 링크 OFFSET_WIDE_M 안에서 터널과 나란한 부분 가운데
  그 자리 지형이 터널 링크 높이보다 OFFSET_DEPTH_M 넘게 높은 곳만 더 지운다. 터널 위 산길(지운 선에 이어지지 않음)과
  터널 입구 근처 지상 도로(지형이 터널 높이와 비슷함)는 남는다. 폭이 OFFSET_MIN_WIDTH_M 보다 좁은 길은 터널 도로로 보지
  않는다(터널 바로 위 좁은 길의 짧은 조각이 터널 범위 규칙에 지워져도 거기서 이어 지우지 않음).
  지형은 읽기만 한다(등고선 잠금, ADR-0018).

터널 범위: 터널 링크 선(차로 가운데)과 터널 차도구간 면을 합쳐, 쌍굴 사이 틈을 메우고(닫힘 연산) 조금 넓힌 면.
같은 입력이면 같은 결과 (AG-05): 원자료 순서와 좌표만 쓴다.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
import shapely.ops
from pyproj import Transformer

from .crs import EPSG_5179
from .linear import ROAD_WIDTH
from .sources import Feature, FieldPick

KINDS = {"2": "tunnel", "4": "underpass"}  # 정밀도로지도 roadtype → 지하 구조 (높이값으로 확인, 코드표 확인 전)
LINK_HALF_WIDTH_M = 2.0  # 링크(차로 가운데 선)를 차로 면으로 넓히는 폭
TUNNEL_GAP_FILL_M = 25.0  # 쌍굴 사이 틈을 이 폭의 두 배까지 메운다
TUNNEL_MARGIN_M = 3.0
PARALLEL_MAX_DEG = 30.0  # 터널 링크와 이 각도 안이면 터널 안 도로로 본다
# 터널에서 벗어난 중심선 (ADR-0022). 성남시 고속도로 터널에서 중심선이 터널 링크에서 벗어난 거리는 최대 약 40 m
OFFSET_WIDE_M = 50.0  # 터널 링크에서 이 거리 안(터널 끝 너머로는 넓히지 않음)만 본다
OFFSET_DEPTH_M = 10.0  # 그 자리 지형이 터널 링크 높이보다 이만큼 넘게 높으면 산 위에 그려지는 것으로 본다 (8~12 m는 성남시 결과가 같음)
OFFSET_STEP_M = 10.0  # 중심선을 이 길이 조각으로 나눠 판정한다
OFFSET_TOUCH_M = 0.5  # 끝점이 이 거리 안이면 이어진 선으로 본다
OFFSET_MIN_WIDTH_M = 6.0  # 이보다 좁은 길(왕복 2차로 미만)은 터널 도로의 중심선으로 보지 않는다. 폭을 모르면 본다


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


def read_tunnel_heights(raw_dir: Path, role: str = "laneLinks") -> dict[str, list[np.ndarray]]:
    """동 자료의 터널 링크(유형 2) 3차원 선 {링크 ID: [(n, 3) EPSG:5179, ...]} (ADR-0022).

    원자료 읽기(sources.read_geojson_5179)는 평면 좌표만 남기므로 높이값은 여기서 따로 읽는다. 같은 링크 ID는 앞의 것만.
    """
    vdir = raw_dir / "vworld"
    mp = vdir / "manifest.json"
    if not mp.exists():
        return {}
    out: dict[str, list[np.ndarray]] = {}
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    for e in sorted(manifest.get("files", []), key=lambda e: e["name"]):
        path = vdir / e["name"]
        if e.get("role") != role or not path.exists():
            continue
        tr = Transformer.from_crs(e.get("crs", "EPSG:4326"), EPSG_5179, always_xy=True)
        for f in json.loads(path.read_text(encoding="utf-8")).get("features", []):
            props = {str(k).lower(): v for k, v in (f.get("properties") or {}).items()}
            lid = str(props.get("id") or "").strip()
            if KINDS.get(_code(props.get("roadtype"))) != "tunnel" or not lid or lid in out:
                continue
            g = f.get("geometry") or {}
            lines = [g.get("coordinates")] if g.get("type") == "LineString" else (
                list(g.get("coordinates") or []) if g.get("type") == "MultiLineString" else [])
            parts = []
            for line in lines:
                c = np.asarray(line, dtype=np.float64)
                if c.ndim != 2 or c.shape[0] < 2 or c.shape[1] < 3 or not np.isfinite(c[:, :3]).all():
                    continue
                x, y = tr.transform(c[:, 0], c[:, 1])
                parts.append(np.column_stack([x, y, c[:, 2]]))
            if parts:
                out[lid] = parts
    return out


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """참인 칸이 이어진 구간 [(시작, 끝 다음)]."""
    out, start = [], None
    for i, v in enumerate(flags.tolist() + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    return out


class Underground:
    """지하 링크 목록과 터널 범위. filter_* 는 지하 것을 뺀 새 목록을 돌려주고 뺀 수를 센다. 좌표는 EPSG:5179.

    heights: 터널 링크 3차원 선 (read_tunnel_heights). 있으면 터널에서 벗어난 중심선도 찾는다 (ADR-0022).
    """

    def __init__(self, links: list[Feature], sections: list[Feature], heights: dict | None = None):
        self.counts: Counter = Counter()
        self.links: dict[str, str] = {}
        tunnel_lines = []
        profiles = []  # (평면 선, 누적 길이, 높이) — 터널 링크 높이
        for f in links:
            kind = KINDS.get(_code(f.props.get("roadtype")))
            lid = str(f.props.get("id") or "").strip()
            if not kind or not lid or lid in self.links:
                continue
            self.links[lid] = kind
            self.counts[f"links:{kind}"] += 1
            tunnel_lines += _parts(shapely.force_2d(f.geom), "LineString") if kind == "tunnel" else []
            for c in (heights or {}).get(lid, []) if kind == "tunnel" else []:
                seg = np.hypot(*np.diff(c[:, :2], axis=0).T)
                if seg.sum() > 0:
                    profiles.append((shapely.LineString(c[:, :2]), np.concatenate([[0.0], np.cumsum(seg)]), c[:, 2]))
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
        # 터널에서 벗어난 중심선을 찾는 띠 (ADR-0022): 링크를 이어 붙인 선 양옆 OFFSET_WIDE_M, 터널 끝 너머로는 넓히지 않는다
        self.profiles = profiles
        self.profile_tree = shapely.STRtree([p[0] for p in profiles]) if profiles else None
        wide = None
        if profiles:
            merged = shapely.line_merge(shapely.MultiLineString([p[0] for p in profiles]))
            wide = shapely.union_all([g.buffer(OFFSET_WIDE_M, cap_style="flat", quad_segs=4)
                                      for g in _parts(merged, "LineString")])
            shapely.prepare(wide)
        self.offset_zone = wide
        self._width = FieldPick(ROAD_WIDTH)

    def _offset_road(self, props: dict) -> bool:
        """터널에서 벗어난 중심선 규칙의 대상이 될 만큼 넓은 길인가 (폭을 모르면 대상)."""
        try:
            w = float(self._width.get(props))
        except (TypeError, ValueError):
            return True
        return not w > 0 or w >= OFFSET_MIN_WIDTH_M

    def _tunnel_z(self, xy: np.ndarray) -> np.ndarray:
        """점마다 가장 가까운 터널 링크의 높이 (링크 위 가장 가까운 자리에서 보간)."""
        pts = shapely.points(xy[:, 0], xy[:, 1])
        idx = self.profile_tree.query_nearest(pts, all_matches=False)[1]
        out = np.empty(len(xy))
        for k, (p, i) in enumerate(zip(pts, idx)):
            line, cum, z = self.profiles[int(i)]
            out[k] = np.interp(line.project(p), cum, z)
        return out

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

    def clip_centerlines(self, features: list[Feature], ground=None) -> list[Feature]:
        """터널 범위 안에서 터널과 나란한 도로중심선 부분을 지운다. 다 지워진 선은 뺀다.

        ground(x, y): EPSG:5179 지형 높이 (모르면 NaN). 주면 터널에서 벗어난 중심선도 지운다 (ADR-0022).
        """
        area = self.tunnel_area
        if area is None:
            return features
        rows: list[tuple[Feature, list | None]] = []  # (피처, 남길 조각 — None 이면 그대로)
        gone = []  # 터널 범위에서 지운 조각
        for f in features:
            g = f.geom
            if g.geom_type not in ("LineString", "MultiLineString") or not area.intersects(g):
                rows.append((f, None))
                continue
            inside = _parts(g.intersection(area), "LineString")
            along = [self._parallel(p) for p in inside]
            keep = [p for p, a in zip(inside, along) if not a]
            removed = sum(p.length for p in inside) - sum(p.length for p in keep)
            if removed <= 0:
                rows.append((f, None))
                continue
            self.counts["centerlines:tunnelRemovedM"] += round(removed)
            if self._offset_road(f.props):
                gone += [p for p, a in zip(inside, along) if a]
            rows.append((f, [p for p in _parts(g.difference(area), "LineString") + keep if p.length > 0.01]))
        if ground is not None and self.offset_zone is not None and gone:
            rows = self._clip_offset(rows, gone, ground)
        out = []
        for f, rest in rows:
            if rest is None:
                out.append(f)
            elif not rest:
                self.counts["centerlines:removed"] += 1
            else:
                self.counts["centerlines:clipped"] += 1
                out.append(Feature(geom=shapely.line_merge(shapely.MultiLineString(rest)), props=f.props))
        return out

    def _clip_offset(self, rows, gone, ground):
        """터널에서 벗어난 중심선 (ADR-0022): 터널 범위에서 지운 선에 이어져 터널 링크 옆을 나란히 가는 부분 중
        그 자리 지형이 터널 링크보다 OFFSET_DEPTH_M 넘게 높은 곳을 지운다."""
        zone = self.offset_zone
        # 후보 구간: 띠 안에서 터널과 나란한 칸이 이어진 곳. (행, 조각, 칸 경계 s, 깊은 칸, 시작 칸, 끝 칸, 시작점, 끝점)
        runs = []
        for r, (f, rest) in enumerate(rows):
            if not self._offset_road(f.props):
                continue
            for j, line in enumerate(_parts(f.geom, "LineString") if rest is None else rest):
                if not zone.intersects(line):
                    continue
                n = max(1, math.ceil(line.length / OFFSET_STEP_M))
                s = np.linspace(0.0, line.length, n + 1)
                pts = shapely.line_interpolate_point(line, s)
                xy = np.column_stack([shapely.get_x(pts), shapely.get_y(pts)])
                mid = (xy[:-1] + xy[1:]) / 2
                cand = shapely.contains_xy(zone, mid[:, 0], mid[:, 1])
                for i in np.nonzero(cand)[0]:
                    cand[i] = self._parallel(shapely.LineString([xy[i], xy[i + 1]]))
                if not cand.any():
                    continue
                k = np.nonzero(cand)[0]
                depth = np.asarray(ground(mid[k, 0], mid[k, 1]), dtype=np.float64) - self._tunnel_z(mid[k])
                deep = np.zeros(n, dtype=bool)
                deep[k] = np.nan_to_num(depth, nan=-np.inf) > OFFSET_DEPTH_M
                runs += [(r, j, s, deep, i0, i1, xy[i0], xy[i1]) for i0, i1 in _runs(cand)]
        if not runs:
            return rows
        # 지운 조각의 끝점에 끝이 닿은 후보 구간에서 시작해, 끝점이 맞닿은 후보 구간으로 넓혀 간다.
        # 터널 위 산길은 지운 선에 닿지 않고, 터널 위를 지나며 평면에서 지운 선과 만나는 길은 끝점이 아닌 곳에서 만난다.
        seed = shapely.MultiPoint([c for p in gone for c in (p.coords[0], p.coords[-1])])
        ends = np.array([e for run in runs for e in run[6:8]])
        tree = shapely.STRtree(shapely.points(ends[:, 0], ends[:, 1]))
        linked = [bool(min(seed.distance(shapely.Point(e)) for e in run[6:8]) <= OFFSET_TOUCH_M) for run in runs]
        todo = [i for i, v in enumerate(linked) if v]
        while todo:
            i = todo.pop()
            for e in runs[i][6:8]:
                for k in tree.query(shapely.Point(e), predicate="dwithin", distance=OFFSET_TOUCH_M):
                    o = int(k) // 2
                    if not linked[o]:
                        linked[o] = True
                        todo.append(o)
        cuts: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for (r, j, s, deep, i0, i1, _, _), ok in zip(runs, linked):
            if ok:
                cuts.setdefault((r, j), []).extend((float(s[i0 + a]), float(s[i0 + b])) for a, b in _runs(deep[i0:i1]))
        out = []
        for r, (f, rest) in enumerate(rows):
            parts = _parts(f.geom, "LineString") if rest is None else rest
            if not any(cuts.get((r, j)) for j in range(len(parts))):
                out.append((f, rest))
                continue
            new, removed = [], 0.0
            for j, line in enumerate(parts):
                pos = 0.0
                for a, b in sorted(cuts.get((r, j), [])):
                    if a - pos > 0.01:
                        new.append(shapely.ops.substring(line, pos, a))
                    removed += b - a
                    pos = b
                if line.length - pos > 0.01:
                    new.append(line if pos == 0.0 else shapely.ops.substring(line, pos, line.length))
            self.counts["centerlines:offsetRemovedM"] += round(removed)
            out.append((f, new))
        return out

    def report(self) -> dict:
        return {
            "basis": "source",
            "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015)."
                    " 터널에서 벗어난 도로중심선은 지운 터널 구간에 이어지고 그 자리 지형이 터널보다 높은 곳만 더 지움 (ADR-0022)",
            "counts": dict(sorted(self.counts.items())),
            "assumed": {"linkHalfWidthM": LINK_HALF_WIDTH_M, "tunnelGapFillM": TUNNEL_GAP_FILL_M,
                        "tunnelMarginM": TUNNEL_MARGIN_M, "parallelMaxDeg": PARALLEL_MAX_DEG,
                        "offsetWideM": OFFSET_WIDE_M, "offsetDepthM": OFFSET_DEPTH_M, "offsetStepM": OFFSET_STEP_M,
                        "offsetTouchM": OFFSET_TOUCH_M, "offsetMinWidthM": OFFSET_MIN_WIDTH_M},
        }
