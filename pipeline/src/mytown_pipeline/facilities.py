"""도로 시설물 (ADR-0014): 정밀도로지도 신호등(C1)을 지주(C6)·주행경로링크(A2)·횡단보도(B3)와 이어 절차 모형으로 만든다.

- 위치는 원자료 점 그대로. 높이는 신호등 높이값 − 지주 높이값(지주 밑동), 없으면 가정값.
- 지주에서 1.5 m보다 멀면 가로대에 매단 가로형, 가까우면 지주에 붙인 세로형.
- 유형 코드의 뜻은 정밀도로지도 코드표를 확인하지 못했다. 성남시 자료를 재 보니 유형 11은 643개 중 96%가
  횡단보도 10 m 안·지주 높이 2.9 m여서 보행 신호등으로 본다(추정). 나머지는 차량 신호등으로 본다(추정).
- 방향: 차량 신호등은 제어하는 주행경로링크의 진행 방향 반대(운전자를 바라봄), 보행 신호등은 가까운 횡단보도 쪽.
- 지주가 없는 신호등(문형식 구조물·터널 등에 달린 것으로 보임)은 구조물 자료가 없어 등기구만 그린다(CN-05).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import shapely

from .config import BuildParams
from .gltf import Primitive
from .surface import CROSSWALK_KINDS, _code, _short_axis, _unit

SOURCE = "vworld-2d:LT_P_C1TRAFFICLIGHT"
PEDESTRIAN_TYPES = ("11",)  # 성남시 실측: 횡단보도 10 m 안 96%, 지주 부착 높이 2.9 m (코드표 확인 전)

GRAY = (128, 132, 136, 255)
HOUSING = (34, 36, 38, 255)
RED = (225, 45, 35, 255)
YELLOW = (245, 175, 25, 255)
GREEN = (35, 205, 110, 255)

POLE_R = 0.14
ARM_W = 0.16
HANGER_W = 0.06
ARM_MERGE_DEG = 12.0  # 같은 쪽으로 뻗은 등기구는 가로대 하나에 단다
# 등기구 (가로, 세로, 깊이) m와 등 색 순서 (가로형: 운전자가 보아 왼쪽부터, 세로형: 위부터). 규격 일반 형태로 가정.
HEADS = {
    "horizontal": ((1.25, 0.42, 0.3), (RED, YELLOW, GREEN)),
    "vertical": ((0.42, 1.25, 0.3), (RED, YELLOW, GREEN)),
    "pedestrian": ((0.40, 0.80, 0.25), (RED, GREEN)),
}
LAMP = 0.26


@dataclass
class Signal:
    id: str
    type: str
    xy: np.ndarray  # 지역 좌표
    z: float | None  # 원자료 높이값
    post_id: str | None
    link_id: str | None
    post: "Post | None" = None
    style: str = "horizontal"
    mount: str = "arm"  # arm | post | none
    height: float = 0.0
    height_note: str = ""
    height_measured: bool = False
    facing: np.ndarray | None = None  # 바라보는 쪽 단위 벡터 (동, 북)
    heading_basis: str = "missing"
    heading_from: str = "none"  # crosswalk | link | road | none
    heading_note: str = ""


@dataclass
class Post:
    id: str
    type: str
    xy: np.ndarray
    z: float | None
    signals: list[Signal] = field(default_factory=list)


def heading_deg(v: np.ndarray) -> float:
    """단위 벡터 (동, 북) → 방위각 (북 0°, 시계 방향)."""
    return round((math.degrees(math.atan2(v[0], v[1])) + 360.0) % 360.0, 1) % 360.0


class TrafficLights:
    """신호등 읽기·정리. read() 뒤 groups 는 (소유 판단 점, 지주 또는 None, 신호등 목록) 묶음."""

    def __init__(self, params: BuildParams):
        self.P = params
        self.counts: Counter = Counter()
        self.signals: list[Signal] = []
        self.posts: dict[str, Post] = {}

    def read(self, lights, posts, links, marks, to_local, directions) -> "TrafficLights":
        P = self.P
        for f in posts:
            g = to_local(f.geom)
            if g.geom_type != "Point":
                continue
            pid = str(f.props.get("id") or "")
            if pid and pid not in self.posts:
                self.posts[pid] = Post(pid, _code(f.props.get("type")), np.array([g.x, g.y]), f.props.get("_z"))
        link_geoms = {}
        for f in links:
            lid = str(f.props.get("id") or "")
            if lid and lid not in link_geoms:
                g = shapely.line_merge(to_local(f.geom)) if f.geom.geom_type == "MultiLineString" else to_local(f.geom)
                if g.geom_type == "MultiLineString":
                    g = max(g.geoms, key=lambda s: s.length)
                if g.geom_type == "LineString" and g.length > 0:
                    link_geoms[lid] = shapely.force_2d(g)
        crosswalks = [shapely.force_2d(to_local(f.geom)) for f in marks
                      if _code(f.props.get("kind")).startswith(CROSSWALK_KINDS) and f.geom.geom_type in ("Polygon", "MultiPolygon")]
        cw_tree = shapely.STRtree(crosswalks) if crosswalks else None

        seen = set()
        for f in lights:
            g = to_local(f.geom)
            sid = str(f.props.get("id") or "")
            if g.geom_type != "Point" or not sid or sid in seen:
                continue
            seen.add(sid)
            s = Signal(sid, _code(f.props.get("type")) or "?", np.array([g.x, g.y]), f.props.get("_z"),
                       str(f.props.get("postid") or "") or None, str(f.props.get("linkid") or "") or None)
            self.counts[f"type:{s.type}"] += 1
            s.post = self.posts.get(s.post_id) if s.post_id else None
            if s.post_id and s.post is None:
                self.counts["postNotFound"] += 1
            pedestrian = s.type in PEDESTRIAN_TYPES
            off = float(np.hypot(*(s.xy - s.post.xy))) if s.post else None
            if s.post is None:
                s.mount = "none"
            elif off > P.signal_arm_min_m:
                s.mount = "arm"
            else:
                s.mount = "post"
            s.style = "pedestrian" if pedestrian else ("vertical" if s.mount == "post" else "horizontal")
            self.counts[f"mount:{s.mount}"] += 1
            self.counts[f"style:{s.style}"] += 1
            # 높이: 신호등 높이값 − 지주 밑동 높이값
            dz = (s.z - s.post.z) if s.post and s.z is not None and s.post.z is not None else None
            if dz is not None and 0.5 < dz < 12.0:
                s.height, s.height_measured = round(dz, 2), True
                s.height_note = "정밀도로지도 높이값의 차 (신호등 − 지주 밑동)"
                self.counts["height:measured"] += 1
            else:
                low = s.mount == "post" or (s.mount == "none" and pedestrian)
                s.height = P.signal_height_post_m if low else P.signal_height_overhead_m
                s.height_note = (f"높이값을 잴 수 없어 {'지주 부착' if low else '가로대'} 신호등의 성남시 중앙값 "
                                 f"{s.height:g} m를 가정")
                self.counts["height:assumed"] += 1
            # 방향
            if pedestrian and cw_tree is not None:
                idx = cw_tree.query_nearest(shapely.Point(*s.xy), max_distance=P.signal_crosswalk_max_m)
                if len(idx):
                    s.facing = self._toward(crosswalks[int(min(idx))], s.xy)
                    s.heading_basis, s.heading_from = "estimated", "crosswalk"
                    s.heading_note = "가장 가까운 횡단보도 건너편 쪽 (보행 신호등)"
            if s.facing is None and s.link_id in link_geoms:
                t = _tangent(link_geoms[s.link_id], s.xy)
                if t is not None:
                    s.facing = -t
                    s.heading_basis, s.heading_from = "estimated", "link"
                    s.heading_note = "제어하는 주행경로링크 진행 방향의 반대 (운전자 쪽)"
            if s.facing is None:
                d = directions.at(*s.xy) if directions is not None else None
                s.facing = d if d is not None else np.array([0.0, 1.0])
                s.heading_basis, s.heading_from = "missing", "road" if d is not None else "none"
                s.heading_note = ("주행경로링크·횡단보도를 찾지 못함 — 모형은 가까운 도로 방향으로 놓았고 앞뒤는 모름"
                                  if d is not None else "주행경로링크·횡단보도·도로를 찾지 못함")
            self.counts[f"heading:{s.heading_from}"] += 1
            if s.post:
                s.post.signals.append(s)
            self.signals.append(s)
        return self

    @staticmethod
    def _toward(poly, xy) -> np.ndarray:
        c = np.array(poly.centroid.coords[0])
        to_c = _unit(c - xy)
        short, ratio = _short_axis(poly)
        if ratio < 1.3:
            return to_c
        across = np.array([-short[1], short[0]])  # 긴 변 = 도로를 건너는 방향
        return across if float(across @ to_c) >= 0 else -across

    def groups(self) -> list[tuple[np.ndarray, Post | None, list[Signal]]]:
        """그릴 단위: 지주 하나와 거기 달린 신호등, 또는 지주 없는 신호등 하나. 지주·신호등 ID 순."""
        out = []
        for pid in sorted(self.posts):
            p = self.posts[pid]
            if p.signals:
                out.append((p.xy, p, sorted(p.signals, key=lambda s: s.id)))
        for s in sorted(self.signals, key=lambda s: s.id):
            if s.post is None:
                out.append((s.xy, None, [s]))
        return out

    def info(self, s: Signal) -> dict:
        # 코드표를 확인하기 전이므로 이름은 "신호등"만 (ADR-0014). 모형을 고른 판단은 종류에 추정으로 적는다.
        kind, note = {
            "pedestrian": ("보행 신호등", "성남시 자료에서 이 유형은 대부분 횡단보도 끝 지주에 2.9 m 높이로 달려 있음"),
            "vertical": ("차량 신호등 (세로형)", "지주에 붙어 있고 보행 신호등 유형이 아님"),
            "horizontal": ("차량 신호등 (가로형)", "지주에서 떨어진 가로대 높이에 달려 있음" if s.mount == "arm"
                           else "지주 ID가 없음 — 보행 신호등 유형이 아니어서 가로형으로 그림"),
        }[s.style]
        return {
            "id": s.id,
            "kind": "trafficLight",
            "name": {"value": "신호등", "basis": "source", "source": SOURCE},
            "detail": {"value": f"유형 코드 {s.type} · {kind}(추정)", "basis": "estimated", "source": SOURCE,
                       "note": f"유형 코드는 원자료 값. {note}. 코드의 뜻은 정밀도로지도 코드표 확인 전 (ADR-0014)"},
            "heightM": {"value": s.height, "basis": "estimated", "source": SOURCE, "note": s.height_note},
            "headingDeg": {"value": heading_deg(s.facing) if s.heading_basis != "missing" else None,
                           "basis": s.heading_basis, "note": s.heading_note,
                           **({"source": "vworld-2d:LT_L_A2LINK"} if s.heading_from == "link" else {})},
            "postId": ({"value": s.post.id, "basis": "source", "source": "vworld-2d:LT_P_C6POSTPOINT"} if s.post else
                       {"value": None, "basis": "missing",
                        "note": "원자료에 지주 ID가 없음 — 문형식 구조물·터널 등에 달린 것으로 보이나 구조물 자료가 없어 등기구만 그림"}),
        }

    def report(self, layers: dict[str, str]) -> dict:
        return {
            "layers": layers,
            "signals": len(self.signals),
            "posts": sum(1 for p in self.posts.values() if p.signals),
            "counts": dict(sorted(self.counts.items())),
            "assumed": {
                "armMinM": self.P.signal_arm_min_m,
                "heightOverheadM": self.P.signal_height_overhead_m,
                "heightPostM": self.P.signal_height_post_m,
                "crosswalkMaxM": self.P.signal_crosswalk_max_m,
                "pedestrianTypes": list(PEDESTRIAN_TYPES),
            },
        }


def _tangent(line, xy) -> np.ndarray | None:
    d = line.project(shapely.Point(*xy))
    a = line.interpolate(max(d - 1.0, 0.0))
    b = line.interpolate(min(d + 1.0, line.length))
    v = np.array([b.x - a.x, b.y - a.y])
    return _unit(v) if math.hypot(*v) > 1e-9 else None


class _Mesh:
    def __init__(self):
        self.pos, self.nor, self.col, self.fid, self.idx = [], [], [], [], []
        self.n = 0

    def _add(self, v, nrm, tris, color, fid):
        self.pos.append(v)
        self.nor.append(nrm)
        self.col.append(np.tile(np.array(color, dtype=np.uint8), (len(v), 1)))
        self.fid.append(np.full(len(v), fid, dtype=np.float32))
        self.idx.append(np.asarray(tris, dtype=np.uint32) + self.n)
        self.n += len(v)

    def box(self, center, u, v, w, size, color, fid):
        """중심과 서로 수직인 단위 축 u, v, w(3차원), 각 축 길이 size 의 상자. 면마다 법선이 따로다."""
        c = np.asarray(center, dtype=np.float64)
        if float(np.dot(np.cross(u, v), w)) < 0:  # 면이 바깥을 보도록 오른손 축으로 (상자는 대칭이라 모양은 같다)
            w = -np.asarray(w, dtype=np.float64)
        axes = [np.asarray(a, dtype=np.float64) * (s / 2) for a, s in zip((u, v, w), size)]
        verts, norms, tris = [], [], []
        for k in range(3):
            a, b, n = axes[(k + 1) % 3], axes[(k + 2) % 3], axes[k]
            nu = n / np.linalg.norm(n)
            for sign in (1.0, -1.0):
                base = len(verts)
                fc = c + sign * n
                quad = [fc - a - b, fc + a - b, fc + a + b, fc - a + b]
                if sign < 0:
                    quad = quad[::-1]
                verts += quad
                norms += [sign * nu] * 4
                tris += [base, base + 1, base + 2, base, base + 2, base + 3]
        self._add(np.array(verts), np.array(norms), tris, color, fid)

    def pole(self, xy, z0, z1, r, color, fid, sides=8):
        """세운 각기둥 (옆면 + 윗면)."""
        ang = (np.arange(sides) + 0.5) * 2 * math.pi / sides
        ring = np.c_[xy[0] + r * np.cos(ang), xy[1] + r * np.sin(ang)]
        verts, norms, tris = [], [], []
        for k in range(sides):
            a, b = ring[k], ring[(k + 1) % sides]
            mid = (ang[k] + ang[(k + 1) % sides] + (2 * math.pi if k == sides - 1 else 0)) / 2
            nrm = [math.cos(mid), math.sin(mid), 0.0]
            base = len(verts)
            verts += [[*a, z0], [*b, z0], [*b, z1], [*a, z1]]
            norms += [nrm] * 4
            tris += [base, base + 1, base + 2, base, base + 2, base + 3]
        base = len(verts)
        verts += [[*p, z1] for p in ring]
        norms += [[0.0, 0.0, 1.0]] * sides
        for k in range(1, sides - 1):
            tris += [base, base + k, base + k + 1]
        self._add(np.array(verts), np.array(norms, dtype=np.float64), tris, color, fid)

    def primitive(self, material: int, count: int) -> Primitive | None:
        if not self.pos:
            return None
        return Primitive(positions=np.vstack(self.pos), normals=np.vstack(self.nor),
                         indices=np.concatenate(self.idx), material=material,
                         colors=np.vstack(self.col).astype(np.uint8),
                         feature_ids=np.concatenate(self.fid), feature_count=count)


UP = np.array([0.0, 0.0, 1.0])


def _head(mesh: _Mesh, s: Signal, center, fid):
    (w, h, d), lamps = HEADS[s.style]
    f = np.array([s.facing[0], s.facing[1], 0.0])
    side = np.array([s.facing[1], -s.facing[0], 0.0])  # 바라보는 쪽에서 오른쪽 = 마주 선 사람의 왼쪽
    mesh.box(center, side, UP, f, (w, h, d), HOUSING, fid)
    n = len(lamps)
    pitch = (w if s.style == "horizontal" else h) / n
    for k, color in enumerate(lamps):
        t = (k + 0.5) * pitch - (w if s.style == "horizontal" else h) / 2
        # 가로형: 운전자(마주 선 사람)가 보아 왼쪽 = 바라보는 쪽 기준 오른쪽(side +)부터 빨강
        offset = side * -t if s.style == "horizontal" else UP * -t
        mesh.box(np.asarray(center) + offset + f * (d / 2 + 0.015), side, UP, f, (LAMP, LAMP, 0.03), color, fid)


def assembly(mesh: _Mesh, post: Post | None, signals: list[Signal], fids: dict[str, int], ground) -> float:
    """지주·가로대·등기구를 메시에 더하고 가장 높은 z 를 돌려준다. ground(x, y) → 지면 높이."""
    top = -math.inf
    if post is None:
        s = signals[0]
        g = float(ground(s.xy[0], s.xy[1]))
        c = np.array([*s.xy, g + s.height])
        _head(mesh, s, c, fids[s.id])
        return float(c[2]) + HEADS[s.style][0][1] / 2
    g = float(ground(post.xy[0], post.xy[1]))
    pole_fid = fids[signals[0].id]  # 지주·가로대는 첫 신호등(ID 순)의 것으로 고른다
    arm_signals = [s for s in signals if s.mount == "arm"]
    # 같은 쪽으로 뻗은 등기구는 한 가로대에 (가장 먼 등기구까지), 가로대 높이는 그 등기구들 위
    arms: list[tuple[float, list[Signal]]] = []
    for s in sorted(arm_signals, key=lambda s: (float(np.hypot(*(s.xy - post.xy))), s.id)):
        ang = math.degrees(math.atan2(*(s.xy - post.xy)[::-1]))
        for a, members in arms:
            if abs((ang - a + 180) % 360 - 180) < ARM_MERGE_DEG:
                members.append(s)
                break
        else:
            arms.append((ang, [s]))
    for _, members in arms:
        arm_z = g + max(s.height + HEADS[s.style][0][1] / 2 for s in members) + 0.12
        top = max(top, arm_z + ARM_W / 2)
        for s in members:
            vec = s.xy - post.xy
            length = float(np.hypot(*vec))
            u = np.array([*(vec / length), 0.0])
            mesh.box(np.array([*(post.xy + vec / 2), arm_z]), u, np.cross(UP, u), UP, (length, ARM_W, ARM_W),
                     GRAY, pole_fid)
            c = np.array([*s.xy, g + s.height])
            head_top = c[2] + HEADS[s.style][0][1] / 2
            gap = arm_z - ARM_W / 2 - head_top
            if gap > 0.02:
                mesh.box([*s.xy, head_top + gap / 2], [1, 0, 0], [0, 1, 0], UP, (HANGER_W, HANGER_W, gap), GRAY, fids[s.id])
            _head(mesh, s, c, fids[s.id])
    for s in signals:
        if s.mount != "post":
            continue
        c = np.array([*s.xy, g + s.height])
        vec = s.xy - post.xy
        dist = float(np.hypot(*vec))
        if dist > POLE_R + 0.05:  # 지주에서 등기구까지 받침대
            u = np.array([*(vec / dist), 0.0])
            mesh.box(np.array([*(post.xy + vec / 2), c[2]]), u, np.cross(UP, u), UP, (dist, 0.08, 0.08), GRAY, fids[s.id])
        _head(mesh, s, c, fids[s.id])
        top = max(top, c[2] + HEADS[s.style][0][1] / 2)
    pole_top = top + 0.15
    mesh.pole(post.xy, g - 0.3, pole_top, POLE_R, GRAY, pole_fid)
    return pole_top
