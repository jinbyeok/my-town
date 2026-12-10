"""건물 벽 글자 보정 (ADR-0023, DR-03-2, CN-05).

공동주택 끝 벽의 단지 이름·동 번호·시공사 이름 같은 글자는 원자료에 없다(대장의 동 명칭은 번호뿐이고 글자 위치·크기가
없다). 운영자가 허용한 3D 모형 화면을 열람해 관찰한 글자를 지역 보정 자료 `regions/<동>/corrections/wall-signs.json`
에 건물 ID 별로 적고, 제작 때마다 다시 적용한다(원자료와 분리, AG-05). 모두 추정값이다.

- 글자(text)와 색·글꼴 갈래(sans·serif)는 화면에서 읽은 것. 상표 그림(로고)·무늬는 적지 않는다(글자만).
- at: 글자 상자 가운데를 벽 위에서 짚은 자리(EPSG:5179). zM: 글자 가운데 높이 − 지면 높이, heightM·widthM: 글자 먹 상자 크기.
  모두 화면에서 짚은 점의 높이·거리로 잰 값이라 0.3 m 안팎 어긋날 수 있다.
- 제작: at 에서 가장 가까운 건물 외곽 변(MAX_GAP_M 안)에 글자 상자를 세운다. 우리 도형의 벽이 화면보다 짧아 글자가 변 밖으로
  나가면 같은 변의 글자들을 함께 SHIFT_MAX_M 까지 벽 안으로 옮긴다(보고서 movedAlongWall). 그래도 나가거나 건물 윗선 위로
  올라가면 그리지 않고 보고서에 남긴다. 상자는 벽 앞 OFFSET_M 에 뜬 사각형이고, 글자 그림은 웹앱이 글꼴로 그린다(타일에는 글자열만).
- 관찰한 글자가 있는 건물은 측벽 자동 동 번호(ADR-0019 _LABEL)를 쓰지 않는다 — 관찰한 번호와 겹치지 않게.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry.polygon import orient

from .gltf import Primitive

SIGNS_FILE = "corrections/wall-signs.json"
FONTS = ("sans", "serif")  # 웹앱 글꼴 갈래 (sans = 굵은 고딕, serif = 명조)
MAX_GAP_M = 1.5  # 짚은 자리와 건물 벽 사이 거리 한도
SHIFT_MAX_M = 1.5  # 우리 도형의 벽이 화면보다 짧을 때 글자를 벽 안으로 옮기는 한도
FIT_TOL_M = 0.05  # 글자 끝이 벽 끝을 넘어도 되는 여유
OFFSET_M = 0.04  # 글자 사각형을 벽 앞으로 띄우는 거리 (벽과 깊이가 겹쳐 깜빡이지 않게)
TEXT_MAX = 12  # 글자 수 한도
SIZE_RANGE_M = (0.3, 12.0)  # 받아들이는 글자 상자 높이·폭
WALL_MERGE_M = 0.05  # 벽 변을 고를 때 이만큼 안에서 한 직선 위에 있는 꼭짓점은 지워 변을 합친다 (entrances 와 같은 값)
EPS = 1e-6


@dataclass(frozen=True)
class SignObs:
    """보정 자료의 글자 하나 (관찰값)."""
    text: str
    at: tuple[float, float]  # EPSG:5179
    z: float  # 지면에서 글자 가운데까지 m
    height: float
    width: float
    color: str  # #rrggbb
    font: str
    wall: str = ""  # 관찰자가 적은 벽 이름 (설명)


@dataclass(frozen=True)
class SignSet:
    source: str
    observed_at: str
    items: dict[str, tuple[SignObs, ...]]  # 건물 ID → 글자들
    file_hash: str

    def report(self) -> dict:
        return {"file": SIGNS_FILE, "source": self.source, "observedAt": self.observed_at,
                "buildings": len(self.items), "signs": sum(len(v) for v in self.items.values())}


@dataclass(frozen=True)
class WallSign:
    """지역 좌표로 세운 글자 사각형. corners = 왼쪽 아래, 오른쪽 아래, 오른쪽 위, 왼쪽 위 (벽 바깥에서 볼 때)."""
    text: str
    color: str
    font: str
    corners: tuple[tuple[float, float, float], ...]
    normal: tuple[float, float, float]


def load_signs(region_dir: Path) -> SignSet | None:
    """지역 보정 자료를 읽는다. 없으면 None. 형식이 틀리면 제작을 멈춘다(틀린 항목을 조용히 빼지 않음)."""
    path = Path(region_dir) / SIGNS_FILE
    if not path.exists():
        return None
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    if raw.get("kind") != "wall-signs":
        raise ValueError(f"{path}: kind 가 wall-signs 가 아님")
    if raw.get("basis") != "estimated":
        raise ValueError(f"{path}: 관찰로 정한 글자는 basis 'estimated' 여야 함 (AG-06)")
    if raw.get("crs") != "EPSG:5179":
        raise ValueError(f"{path}: crs 는 EPSG:5179 여야 함")
    items: dict[str, tuple[SignObs, ...]] = {}
    for item in raw.get("items", []):
        bid = str(item.get("building") or "")
        if not bid:
            raise ValueError(f"{path}: 건물 ID(building)가 없는 항목")
        if bid in items:
            raise ValueError(f"{path}: 건물 {bid} 가 두 번 있음")
        obs = []
        for s in item.get("signs", []):
            text = s.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX or text != text.strip():
                raise ValueError(f"{path}: {bid} 의 글자 {text!r} 는 앞뒤 빈칸 없는 {TEXT_MAX}자 이하 글자열이어야 함")
            at = s.get("at")
            if not (isinstance(at, list) and len(at) == 2 and all(isinstance(v, (int, float)) for v in at)):
                raise ValueError(f"{path}: {bid} '{text}' 의 at 은 [x, y] (EPSG:5179)")
            size = [s.get("zM"), s.get("heightM"), s.get("widthM")]
            if not all(isinstance(v, (int, float)) for v in size):
                raise ValueError(f"{path}: {bid} '{text}' 의 zM·heightM·widthM 은 잰 값(m)이어야 함")
            z, h, w = (float(v) for v in size)
            if not (SIZE_RANGE_M[0] <= h <= SIZE_RANGE_M[1] and SIZE_RANGE_M[0] <= w <= SIZE_RANGE_M[1]):
                raise ValueError(f"{path}: {bid} '{text}' 의 글자 상자 {w}×{h} m 가 {SIZE_RANGE_M} m 밖")
            if z - h / 2 < 0:
                raise ValueError(f"{path}: {bid} '{text}' 가 지면 아래로 내려감 (zM {z}, heightM {h})")
            color = s.get("color")
            if not (isinstance(color, str) and len(color) == 7 and color[0] == "#"
                    and all(c in "0123456789abcdef" for c in color[1:])):
                raise ValueError(f"{path}: {bid} '{text}' 의 색 {color!r} 는 소문자 #rrggbb 가 아님")
            font = s.get("font")
            if font not in FONTS:
                raise ValueError(f"{path}: {bid} '{text}' 의 font {font!r} 는 {FONTS} 가 아님")
            obs.append(SignObs(text=text, at=(float(at[0]), float(at[1])), z=z, height=h, width=w, color=color,
                               font=font, wall=str(s.get("wall", ""))))
        if not obs:
            raise ValueError(f"{path}: {bid} 에 글자가 없음")
        items[bid] = tuple(obs)
    return SignSet(source=str(raw["source"]), observed_at=str(raw["observedAt"]), items=items,
                   file_hash=hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())


def _locate(obs: SignObs, footprint, origin: tuple[float, float]):
    """at 에서 가장 가까운 외곽 변. (거리, 변 시작점, 변 방향, 변 길이, 변 위 거리 s, 변 번호) 또는 None.

    원자료 도형은 한 벽이 한 직선 위의 여러 변으로 나뉘기도 해서(꼭짓점이 벽 가운데에 있음), 그대로 재면 벽이 짧아 글자가
    빠진다. WALL_MERGE_M 안에서 한 직선 위에 있는 꼭짓점은 지워 변을 합친 뒤 고른다."""
    ox, oy = origin
    p = np.array([obs.at[0] - ox, obs.at[1] - oy])
    ring = np.asarray(orient(footprint.simplify(WALL_MERGE_M), sign=1.0).exterior.coords)
    best = None
    for k, (a, c) in enumerate(zip(ring[:-1], ring[1:])):
        e = c - a
        length = float(np.hypot(*e))
        if length < EPS:
            continue
        t = e / length
        s = float(np.clip((p - a) @ t, 0.0, length))
        d = float(np.hypot(*(p - (a + t * s))))
        if best is None or d < best[0] - EPS:
            best = (d, a, t, length, float((p - a) @ t), k)
    return best


def _fit(obs: SignObs, s: float, length: float) -> tuple[float, float]:
    """변 안에 글자가 들어가게 s 를 옮길 수 있는 범위 [lo, hi] (옮김 값)."""
    return obs.width / 2 - FIT_TOL_M - s, length - obs.width / 2 + FIT_TOL_M - s


def _quad(obs: SignObs, a, t, s: float, sample_local, top_z: float) -> tuple[WallSign | None, str | None]:
    n = np.array([t[1], -t[0]])  # 반시계 고리의 바깥 법선
    foot = a + t * s
    ground = float(sample_local(np.array([foot[0]]), np.array([foot[1]]))[0])
    z0, z1 = ground + obs.z - obs.height / 2, ground + obs.z + obs.height / 2
    if z1 > top_z + 0.05:
        return None, f"글자 위끝({z1 - ground:.1f} m)이 건물 높이({top_z - ground:.1f} m) 위로 올라감"
    right = t  # 벽 바깥에서 보면 오른쪽 = 보는 방향(−n) × 위 = 반시계 고리의 변 방향
    c = foot + n * OFFSET_M
    lo, hi = c - right * obs.width / 2, c + right * obs.width / 2
    corners = ((lo[0], lo[1], z0), (hi[0], hi[1], z0), (hi[0], hi[1], z1), (lo[0], lo[1], z1))
    rounded = tuple(tuple(round(float(v), 4) for v in q) for q in corners)
    return WallSign(text=obs.text, color=obs.color, font=obs.font, corners=rounded,
                    normal=(round(float(n[0]), 6), round(float(n[1]), 6), 0.0)), None


def place_signs(obs_list, footprint, origin: tuple[float, float], sample_local, top_z: float):
    """한 건물의 관찰한 글자들을 가장 가까운 외곽 벽에 세운다. [(관찰, 글자 또는 None, 까닭 또는 None, 옮긴 m)].

    같은 벽 변에 놓인 글자들은 함께 움직인다: 우리 건물 도형의 벽이 화면보다 짧아 글자가 벽 밖으로 나가면, 모두가 벽 안에
    들어가는 가장 작은 옮김(SHIFT_MAX_M 까지)을 함께 준다(글자 줄의 가운데 맞춤을 지킴). 그래도 안 되면 각자 판단한다.
    """
    located = []
    for obs in obs_list:
        loc = _locate(obs, footprint, origin)
        if loc is None:
            located.append((obs, None, "건물 외곽이 비었음"))
        elif loc[0] > MAX_GAP_M:
            located.append((obs, None, f"건물 벽에서 {loc[0]:.1f} m 떨어짐"))
        else:
            located.append((obs, loc, None))
    groups: dict[int, list[int]] = {}
    for i, (_, loc, _) in enumerate(located):
        if loc is not None:
            groups.setdefault(loc[5], []).append(i)
    shift = {}
    for members in groups.values():
        lo, hi = -SHIFT_MAX_M, SHIFT_MAX_M
        for i in members:
            obs, loc, _ = located[i]
            a_lo, a_hi = _fit(obs, loc[4], loc[3])
            lo, hi = max(lo, a_lo), min(hi, a_hi)
        if lo <= hi:
            common = min(max(0.0, lo), hi)
            for i in members:
                shift[i] = common
    out = []
    for i, (obs, loc, why) in enumerate(located):
        if loc is None:
            out.append((obs, None, why, 0.0))
            continue
        _, a, t, length, s, _ = loc
        d = shift.get(i)
        if d is None:  # 함께 옮겨 맞출 수 없음: 혼자 맞춰 본다
            a_lo, a_hi = _fit(obs, s, length)
            lo, hi = max(-SHIFT_MAX_M, a_lo), min(SHIFT_MAX_M, a_hi)
            if lo > hi:
                out.append((obs, None, f"글자 폭 {obs.width:g} m 가 벽({length:.1f} m) 밖으로 {SHIFT_MAX_M:g} m 넘게 나감", 0.0))
                continue
            d = min(max(0.0, lo), hi)
        ws, why = _quad(obs, a, t, s + d, sample_local, top_z)
        out.append((obs, ws, why, round(d, 2)))
    return out


def apply_signs(buildings: list, signs: SignSet | None, origin: tuple[float, float], sample_local) -> dict:
    """보정 자료의 글자를 건물 벽에 세우고 건물 정보 wallSigns 를 채운다. 보고서 항목을 돌려준다."""
    if signs is None:
        return {"available": False}
    by_key = {b.key: b for b in buildings}
    drawn, skipped, moved, not_found, replaced = 0, [], [], [], 0
    for bid in sorted(signs.items):
        b = by_key.get(bid)
        if b is None:
            not_found.append(bid)
            continue
        placed = []
        for obs, ws, why, d in place_signs(signs.items[bid], b.footprint, origin, sample_local, b.top_z):
            if ws is None:
                skipped.append({"building": bid, "text": obs.text, "wall": obs.wall, "reason": why})
                continue
            placed.append(ws)
            if d:
                moved.append({"building": bid, "text": obs.text, "wall": obs.wall, "shiftM": d})
        if not placed:
            continue
        drawn += len(placed)
        b.signs = placed
        b.info["wallSigns"] = {
            "value": [ws.text for ws in placed], "basis": "estimated", "source": signs.source,
            "note": f"관찰 {signs.observed_at}: 3D 모형 화면에서 끝 벽 글자를 읽고 자리·높이·크기를 잼. 글꼴·색은 비슷하게 고른"
                    " 것이고 상표 그림은 그리지 않음 (ADR-0023)"}
        if b.facade is not None and b.facade.label:
            b.facade = replace(b.facade, label=0)
            fv = b.info.get("facade", {}).get("value")
            if isinstance(fv, dict):
                fv.pop("sideLabel", None)
            replaced += 1
    return {"available": True, **signs.report(), "drawn": drawn, "movedAlongWall": moved, "skipped": skipped,
            "notInRegion": not_found, "autoLabelsReplaced": replaced}


def signs_primitive(buildings: list, material: int) -> tuple[Primitive, list[dict]] | None:
    """건물들의 글자 사각형과 글자 목록 (노드 extras 'signs').

    UV: u 는 글자 왼쪽 0 → 오른쪽 1, v 는 글자 목록 i 번째 줄의 위 i/n → 아래 (i+1)/n (그림 위쪽이 v = 0).
    웹앱이 글자 목록으로 n 줄짜리 그림을 그려 붙인다.
    """
    quads = [ws for b in buildings for ws in getattr(b, "signs", [])]
    if not quads:
        return None
    n = len(quads)
    pos = np.array([q for ws in quads for q in ws.corners], dtype=np.float64)
    nor = np.repeat(np.array([ws.normal for ws in quads], dtype=np.float64), 4, axis=0)
    uv = np.array([[u, (i + dv) / n] for i in range(n) for u, dv in ((0, 1), (1, 1), (1, 0), (0, 0))],
                  dtype=np.float64)
    base = np.arange(n, dtype=np.uint32)[:, None] * 4
    idx = (base + np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)).ravel()
    meta = [{"text": ws.text, "color": ws.color, "font": ws.font} for ws in quads]
    return Primitive(positions=pos, normals=nor, indices=idx, material=material, uvs=uv), meta
