"""건물 1층 현관 보정 (ADR-0023, IN-09, DR-03-2).

공동주택 동 현관(계단실 앞에 붙은 1층 높이 현관 상자와 출입문)은 원자료(도로명주소 건물 도형·출입구)에 없다 —
도로명주소 출입구는 주소마다 대표 출입구 하나라 단지 입구만 나온다. 운영자가 허용한 화면을 열람해 관찰한 현관 상자를
지역 보정 자료 `regions/<동>/corrections/building-entrances.json` 에 건물 ID 별로 적고, 제작 때마다 다시 적용한다
(원자료와 분리, AG-05). 모두 추정값이다.

- 상자 바닥 윤곽(EPSG:5179): 2D 일반 지도의 건물에 붙은 작은 구조물 자리. 있음은 3D 모형 화면에서 확인한다.
- topM: 3D 모형 화면에서 상자 지붕을 짚은 높이 − 지면 높이 (잰 값).
- 상자와 건물 벽 사이 틈(지도 선 굵기 때문)은 MAX_GAP_M 까지 메운다. 더 떨어져 있으면 현관 상자로 보지 않고 보고서에 남긴다.
- 출입문: 상자에서 건물 바깥쪽(벽의 바깥 법선)을 향한 면 가운데. 폭·높이는 화면에서 잴 수 없어 DOOR_* 추정값.
  셰이더가 그 면(_FACADE 벽 종류 4, 넷째 값 1)에 문을 그린다. 상자의 다른 면은 민 벽(벽 종류 4, 넷째 값 0).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

ENTRANCES_FILE = "corrections/building-entrances.json"
WALL_ENTRANCE = 4  # _FACADE 셋째 값: 현관 상자 벽 (넷째 값 1 = 출입문이 있는 면)
DOOR_WIDTH_M = 1.8  # 공동현관 양여닫이 유리문 폭 — 화면에서 잴 수 없는 추정값 (엔진 ENTRANCE_SHAPE 와 같은 값)
DOOR_HEIGHT_M = 2.3
MAX_GAP_M = 1.0  # 지도 사각형과 건물 벽 사이 틈을 이 거리까지 메운다
WALL_TIE_M = 0.3  # 상자 가운데에서 벽 변까지 거리가 이만큼 안으로 비슷하면 긴 변을 상자가 붙은 벽으로 본다
WALL_MERGE_M = 0.05  # 벽 변을 고를 때 이만큼 안에서 한 직선 위에 있는 꼭짓점은 지워 변을 합친다
TOP_RANGE_M = (2.8, 6.0)  # 잰 상자 높이로 받아들이는 범위 (1층 높이 상자, 하한은 문틀이 지붕 판 띠 아래에 들어가는 높이)
SINK_M = 0.3  # 상자 바닥을 지면 아래로 (건물과 같게)
EPS = 1e-6


@dataclass(frozen=True)
class EntranceObs:
    """보정 자료의 현관 상자 하나 (관찰값)."""
    eid: str
    coords: tuple[tuple[float, float], ...]  # EPSG:5179 바닥 윤곽
    top: float  # 지면에서 상자 지붕까지 m
    note: str = ""


@dataclass(frozen=True)
class EntranceSet:
    source: str
    observed_at: str
    roof_color: tuple[int, int, int] | None  # 관찰한 상자 지붕 색 (없으면 건물 지붕 색)
    items: dict[str, tuple[EntranceObs, ...]]  # 건물 ID → 상자들
    file_hash: str

    def report(self) -> dict:
        return {"file": ENTRANCES_FILE, "source": self.source, "observedAt": self.observed_at,
                "buildings": len(self.items), "entrances": sum(len(v) for v in self.items.values())}


@dataclass(frozen=True)
class Vestibule:
    """지역 좌표로 바꾼 현관 상자."""
    eid: str
    polygon: Polygon  # 지역 좌표, 반시계
    base_z: float
    top_z: float
    door_edge: int  # 출입문이 있는 외곽 변 번호
    door: tuple[float, float, float]  # 출입문 가운데 (지역 좌표 x, y, 문 앞 지면 높이)
    roof_color: tuple[int, int, int] | None = None


def load_entrances(region_dir: Path) -> EntranceSet | None:
    """지역 보정 자료를 읽는다. 없으면 None. 형식이 틀리면 제작을 멈춘다(틀린 항목을 조용히 빼지 않음)."""
    path = Path(region_dir) / ENTRANCES_FILE
    if not path.exists():
        return None
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    if raw.get("kind") != "building-entrances":
        raise ValueError(f"{path}: kind 가 building-entrances 가 아님")
    if raw.get("basis") != "estimated":
        raise ValueError(f"{path}: 관찰로 정한 현관은 basis 'estimated' 여야 함 (AG-06)")
    if raw.get("crs") != "EPSG:5179":
        raise ValueError(f"{path}: crs 는 EPSG:5179 여야 함")
    roof = (raw.get("colors") or {}).get("roof")
    roof_color = _rgb(path, roof) if roof is not None else None
    items: dict[str, tuple[EntranceObs, ...]] = {}
    seen: set[str] = set()
    for item in raw.get("items", []):
        bid = str(item.get("building") or "")
        if not bid:
            raise ValueError(f"{path}: 건물 ID(building)가 없는 항목")
        if bid in items:
            raise ValueError(f"{path}: 건물 {bid} 가 두 번 있음")
        obs = []
        for e in item.get("entrances", []):
            eid = str(e.get("id") or "")
            if not eid or eid in seen:
                raise ValueError(f"{path}: {bid} 의 현관 id {eid!r} 가 비었거나 겹침")
            seen.add(eid)
            coords = tuple((float(x), float(y)) for x, y in e.get("polygon", []))
            if len(coords) < 3 or not Polygon(coords).is_valid or Polygon(coords).area < 1.0:
                raise ValueError(f"{path}: {eid} 의 polygon 이 올바른 면이 아님")
            top = e.get("topM")
            if not isinstance(top, (int, float)) or not TOP_RANGE_M[0] <= top <= TOP_RANGE_M[1]:
                raise ValueError(f"{path}: {eid} 의 topM {top!r} 는 {TOP_RANGE_M} m 안의 잰 값이어야 함")
            obs.append(EntranceObs(eid=eid, coords=coords, top=float(top), note=str(e.get("note", ""))))
        if not obs:
            raise ValueError(f"{path}: {bid} 에 현관이 없음")
        items[bid] = tuple(obs)
    return EntranceSet(source=str(raw["source"]), observed_at=str(raw["observedAt"]), roof_color=roof_color,
                       items=items, file_hash=hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())


def _rgb(path, v) -> tuple[int, int, int]:
    if not (isinstance(v, str) and len(v) == 7 and v[0] == "#"):
        raise ValueError(f"{path}: 색 {v!r} 는 #rrggbb 가 아님")
    return int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)


def vestibule_of(obs: EntranceObs, footprint, origin: tuple[float, float], sample_local,
                 roof_color=None) -> tuple[Vestibule | None, str | None]:
    """관찰한 상자를 건물 벽에 붙인다. (상자, None) 또는 (None, 그리지 않은 까닭)."""
    ox, oy = origin
    box = orient(Polygon([(x - ox, y - oy) for x, y in obs.coords]), sign=1.0)
    fp = orient(footprint, sign=1.0)
    gap = float(fp.distance(box))
    if gap > MAX_GAP_M:
        return None, f"건물 벽에서 {gap:.1f} m 떨어짐 (현관 상자로 보지 않음)"
    # 가장 가까운 벽 변과 그 바깥 법선. 거리가 WALL_TIE_M 안으로 비슷한 변이 여럿이면 긴 변 — 계단실 홈 앞 상자는
    # 홈 모서리가 가장 가까워 짧은 홈 옆벽이 뽑히므로, 홈 양옆으로 이어지는 본 벽을 고른다. 한 직선 위에서 잘게
    # 나뉜 변은 합쳐서 길이를 잰다 (WALL_MERGE_M)
    ring = np.asarray(orient(fp.simplify(WALL_MERGE_M), sign=1.0).exterior.coords)
    c = box.centroid
    seg = [shapely.LineString([ring[i], ring[i + 1]]) for i in range(len(ring) - 1)]
    dist = [round(s.distance(c), 9) for s in seg]
    near = [i for i in range(len(seg)) if dist[i] <= min(dist) + WALL_TIE_M]
    k = min(near, key=lambda i: (-round(seg[i].length, 9), dist[i], i))
    d = ring[k + 1] - ring[k]
    n = np.array([d[1], -d[0]]) / np.hypot(*d)
    # 틈 메우기: 상자를 벽 쪽으로 (틈 + 0.5 m) 민 것과 합친 볼록 껍질에서 건물을 뺀다
    shift = gap + 0.5
    hull = shapely.union(box, affinity.translate(box, -n[0] * shift, -n[1] * shift)).convex_hull
    part = hull.difference(fp)
    parts = [g for g in getattr(part, "geoms", [part]) if g.geom_type == "Polygon"]
    if not parts:
        return None, "건물 도형 안에 들어감"
    poly = orient(shapely.set_precision(max(parts, key=lambda g: g.area), 0.001), sign=1.0)
    if poly.area < 1.0:
        return None, "벽 밖 넓이가 1 m² 보다 작음"
    # 출입문 면: 바깥 법선이 벽의 바깥 법선과 거의 같은 변 중 가장 바깥, 문이 들어갈 길이
    pts = np.asarray(poly.exterior.coords)
    best, best_key = None, None
    for i in range(len(pts) - 1):
        e = pts[i + 1] - pts[i]
        length = float(np.hypot(*e))
        if length < DOOR_WIDTH_M + 0.4:
            continue
        m = np.array([e[1], -e[0]]) / length
        if float(m @ n) < 0.9:
            continue
        key = (round(float(((pts[i] + pts[i + 1]) / 2) @ n), 6), -i)
        if best_key is None or key > best_key:
            best, best_key = i, key
    if best is None:
        return None, "출입문이 들어갈 바깥 면을 찾지 못함"
    mid = (pts[best] + pts[best + 1]) / 2
    ground = sample_local(np.array([mid[0]]), np.array([mid[1]]))
    door_ground = float(ground[0])
    under = sample_local(pts[:-1, 0], pts[:-1, 1])
    base_z = float(np.min(under)) - SINK_M
    door = (round(float(mid[0]), 2), round(float(mid[1]), 2), round(door_ground, 2))
    return Vestibule(eid=obs.eid, polygon=poly, base_z=base_z, top_z=door_ground + obs.top, door_edge=best,
                     door=door, roof_color=roof_color), None


def apply_entrances(buildings: list, entrances: EntranceSet | None, origin: tuple[float, float], sample_local) -> dict:
    """보정 자료의 현관 상자를 건물에 붙이고 건물 정보 entrances(IN-09)를 채운다. 보고서 항목을 돌려준다."""
    if entrances is None:
        return {"available": False}
    by_key = {b.key: b for b in buildings}
    drawn, skipped, not_found = 0, [], []
    for bid in sorted(entrances.items):
        b = by_key.get(bid)
        if b is None:
            not_found.append(bid)
            continue
        vs = []
        for obs in entrances.items[bid]:
            v, why = vestibule_of(obs, b.footprint, origin, sample_local, entrances.roof_color)
            if v is None:
                skipped.append({"id": obs.eid, "building": bid, "reason": why})
            else:
                vs.append(v)
        if not vs:
            continue
        drawn += len(vs)
        b.entrances = vs
        b.info["entrances"] = {
            "value": [list(v.door) for v in vs], "basis": "estimated", "source": entrances.source,
            "note": f"관찰 {entrances.observed_at}: 2D 일반 지도의 현관 상자 자리를 3D 모형 화면에서 확인하고 상자 높이를 잼."
                    f" 출입문은 상자 바깥 면 가운데로 추정(폭 {DOOR_WIDTH_M:g} m·높이 {DOOR_HEIGHT_M:g} m 추정), 위치는 문 가운데"
                    " 지역 좌표(x 동·y 북·z 문 앞 지면 높이) (ADR-0023)"}
    return {"available": True, **entrances.report(), "drawn": drawn, "skipped": skipped, "notInRegion": not_found}


def vestibule_walls(v: Vestibule, style_id: int):
    """상자 벽. 정점 4개씩. _WALL = (면 가운데 0 기준 가로 m, 문 앞 지면 기준 높이 m),
    _FACADE = (양식, 상자 높이 × 10 (지붕 판 띠 자리), 4, 문 면 1).

    건물 벽에 닿은 안쪽 면(바깥 법선이 건물 쪽)은 보이지 않으므로 만들지 않는다.
    """
    pts = np.asarray(v.polygon.exterior.coords)
    door_ground = v.door[2]
    top10 = int(min(255, max(0, round((v.top_z - door_ground) * 10))))
    verts, normals, walls, codes = [], [], [], []
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        e = p1 - p0
        length = float(np.hypot(*e))
        if length < EPS:
            continue
        m = np.array([e[1], -e[0], 0.0]) / length
        if i != v.door_edge and _hidden(v, i):
            continue
        verts += [[*p0, v.base_z], [*p1, v.base_z], [*p1, v.top_z], [*p0, v.top_z]]
        normals += [m] * 4
        h0, h1 = v.base_z - door_ground, v.top_z - door_ground
        walls += [[-length / 2, h0], [length / 2, h0], [length / 2, h1], [-length / 2, h1]]
        codes += [[style_id, top10, WALL_ENTRANCE, int(i == v.door_edge)]] * 4
    if not verts:
        z = np.zeros((0, 3))
        return z, z, np.zeros(0, dtype=np.int64), np.zeros((0, 2), np.float32), np.zeros((0, 4), np.uint8), \
            np.zeros(0, np.uint16)
    nq = len(verts) // 4
    base = np.arange(nq) * 4
    tris = np.column_stack([base, base + 1, base + 2, base, base + 2, base + 3]).reshape(-1)
    return (np.asarray(verts, dtype=np.float64), np.asarray(normals, dtype=np.float64), tris,
            np.asarray(walls, dtype=np.float32), np.asarray(codes, dtype=np.uint8), np.zeros(nq * 4, np.uint16))


def _hidden(v: Vestibule, i: int) -> bool:
    """i 번째 변이 건물 벽에 붙은 안쪽 면인지: 출입문 면의 반대쪽을 향한다."""
    pts = np.asarray(v.polygon.exterior.coords)
    e, f = pts[i + 1] - pts[i], pts[v.door_edge + 1] - pts[v.door_edge]
    m = np.array([e[1], -e[0]]) / np.hypot(*e)
    n = np.array([f[1], -f[0]]) / np.hypot(*f)
    return float(m @ n) < -0.9
