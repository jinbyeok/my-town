"""도면 기반 건물 형태 (ADR-0031, DR-03-2).

환경영향평가서·환경보전방안서처럼 공개된 문서의 배치도·입면도·단면도에서 읽은 건물 모양을 단지마다 파일 하나
`regions/<동>/corrections/drawing-buildings/<단지 ID>.json` 에 적고, 제작 때마다 다시 적용한다(원자료와 분리, AG-05).
외곽 하나를 높이만큼 돌출하는 기본 방식(buildings.py)으로는 그릴 수 없는 건물에 쓴다 — 위로 갈수록 얇아지는 탑,
둥근 입면, 아래와 위의 윤곽이 다른 외피, 공중 연결통로, 난간 안쪽이 낮은 옥상.

단지마다 배치도(frame)와 1층 바닥 높이가 따로다. 건물 id 와 바꿀 원자료 건물(replaces)은 동 안에서 겹치지 않아야 한다.

자료 (길이 m, 윤곽은 배치도 그림의 화소 좌표):
- documents: 근거 문서와 그림. 건물마다 evidence 로 가리킨다. 근거가 없는 건물은 읽지 않는다(CN-05, AG-06).
- frame: 배치도 그림을 지도에 맞춘 값 — 기준점 화소 ↔ 경위도, 축척(m/화소), 그림 x축이 정동에서 반시계로 돈 각.
- outlines: 이름 → 화소 윤곽. curve 이면 곡선으로 그려진 외곽이라 점 사이를 곡선(구심 Catmull-Rom)으로 잇는다.
  corners 에 적은 꼭짓점(px 의 차례)은 모서리로 두고, 모서리끼리 이은 변은 곧은 변이다.
- buildings: 건물 정보(info), 바꿀 원자료 건물 ID(replaces), 부품(parts).
부품 하나 = 높이별 단면(sections)을 이은 입체. 높이는 1층 바닥 기준이고 단면 사이는 곧게 잇는다.
- 단면: outline + (toOutline·mix 두 윤곽 섞기) + (scale 기준점 둘레 축소) + (insetM 안쪽으로 물림, 음수면 밖으로).
  부품 안의 윤곽이 꼭짓점 수가 같으면 차례대로 꼭짓점끼리 잇고, 다르면 중심에서 본 각도로 같은 수만큼 다시 잰다.
- bands: 높이 띠마다 벽색과 창 배열. roof: 윗면 색과 난간(옥상 바닥이 난간보다 낮은 건물). underside: 떠 있는 부품의 밑면.
- seam: 입면을 가르는 이음 홈. splitZ 위에서는 홈이 끝까지 갈라져 두 조각이 된다(롯데월드타워 꼭대기).

그림에서 읽은 모양·치수·색은 모두 추정값(estimated)이다. 문서 글·표에 적힌 값(이름·층수·최고높이)만 출처 값으로 둘 수 있다.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from .buildings import FACADE_STYLES, WALL_BLANK, WALL_WINDOWS, Building, _flat_attrs, _roof
from .crs import lonlat_to_5179

DRAWINGS_DIR = "corrections/drawing-buildings"  # 단지마다 <단지 ID>.json
OLD_DRAWINGS_FILE = "corrections/drawing-buildings.json"  # 동마다 하나이던 옛 자리
DRAWINGS_ALGORITHM = "drawings-v2"
BASE_BELOW_M = 0.3  # 바닥은 최저 지면보다 이만큼 더 내려 틈을 없앤다 (buildings.py 와 같음)
CURVE_STEP_M = 1.0  # 각도로 다시 재기 전에 곡선을 잇는 점 간격
FACET_M = 3.2  # 곡선 벽 한 면의 목표 길이 (창이 있으면 창 간격의 정수배)
SEAM_CHAIN = 48  # 이음 홈으로 나뉜 반쪽 고리의 점 수
MITRE_LIMIT = 2.5  # 물린 윤곽 모서리가 튀어나가지 않게 하는 한도
HEIGHT_TOLERANCE_M = 0.05  # 건물 높이와 가장 높은 부품의 차
OVERLAP_REPORT = 0.2  # 원자료 건물이 이 비율보다 많이 겹치는데 replaces 에 없으면 보고한다
INFO_KEYS = ("name", "use", "floors", "address")
MISSING = {"value": None, "basis": "missing"}


@dataclass(frozen=True)
class Frame:
    """배치도 화소 → 지도. 화소 y 는 아래로 자란다."""
    anchor_px: tuple[float, float]
    anchor_lonlat: tuple[float, float]
    rotation_deg: float  # 그림 x축이 정동에서 반시계로 돈 각
    m_per_px: float

    def enu(self, px: np.ndarray) -> np.ndarray:
        """기준점에서 정동·정북으로 잰 거리 m."""
        d = (np.asarray(px, dtype=np.float64) - self.anchor_px) * [self.m_per_px, -self.m_per_px]
        c, s = math.cos(math.radians(self.rotation_deg)), math.sin(math.radians(self.rotation_deg))
        return np.column_stack([d[:, 0] * c - d[:, 1] * s, d[:, 0] * s + d[:, 1] * c])

    def to_5179(self, px: np.ndarray) -> np.ndarray:
        """경위도를 거쳐 바꾼다 — EPSG:5179 격자의 북쪽은 정북과 조금(서울에서 약 0.2°) 다르다."""
        en = self.enu(px)
        lon, lat = self.anchor_lonlat
        a, e2 = 6378137.0, 0.00669438002290  # GRS80 ≈ WGS84
        w = 1.0 - e2 * math.sin(math.radians(lat)) ** 2
        east = math.radians(1.0) * a / math.sqrt(w) * math.cos(math.radians(lat))
        north = math.radians(1.0) * a * (1.0 - e2) / w ** 1.5
        x, y = lonlat_to_5179(lon + en[:, 0] / east, lat + en[:, 1] / north)
        return np.column_stack([x, y])

    def anchor_5179(self) -> np.ndarray:
        return np.array(lonlat_to_5179(*self.anchor_lonlat))


@dataclass(frozen=True)
class Windows:
    style: str
    rows: int  # 그리는 층(칸 줄) 수
    floor_h: float
    bay: float
    base_z: float  # 0층 바닥 (1층 바닥 기준 m)
    within: tuple[float, float, float, float] | None = None  # 맨 아래 윤곽에서 변 가운데가 이 화소 상자 안인 벽만 창


@dataclass(frozen=True)
class Band:
    top: float
    color: tuple[int, int, int]
    windows: Windows | None


@dataclass(frozen=True)
class Section:
    z: float
    outline: str
    to_outline: str | None
    mix: float
    scale: float
    inset: float


@dataclass(frozen=True)
class Seam:
    line: tuple[tuple[float, float], tuple[float, float]]  # 홈 가운데 선 (화소)
    widths: tuple[tuple[float, float], ...]  # (높이, 폭 m)
    depth: float
    split_z: float | None
    color: tuple[int, int, int]


@dataclass(frozen=True)
class Part:
    pid: str
    sections: tuple[Section, ...]
    bands: tuple[Band, ...]
    roof_color: tuple[int, int, int]
    parapet: float  # 난간 두께 (0 이면 평평한 윗면)
    floor_z: float  # 난간 안쪽 옥상 바닥
    underside: bool
    seam: Seam | None


@dataclass(frozen=True)
class DrawingBuilding:
    bid: str
    info: dict
    height: dict
    evidence: tuple[str, ...]
    replaces: tuple[str, ...]
    parts: tuple[Part, ...]
    note: str | None


@dataclass
class DrawingSet:
    """단지 하나의 도면 자료."""
    site: str  # 단지 ID = 파일 이름
    file: str  # 지역 폴더에서 본 경로
    source: str
    observed_at: str
    documents: list[dict]
    frame: Frame
    outlines: dict[str, np.ndarray]  # 화소, 반시계(지도에서 볼 때)
    curves: dict[str, np.ndarray]  # 곡선 윤곽 이름 → 꼭짓점마다 모서리인지
    buildings: list[DrawingBuilding]
    file_hash: str
    references: dict[str, np.ndarray] = field(default_factory=dict)  # 건물이 아닌 참고 윤곽 (대지경계 등)


def load_drawings(region_dir: Path) -> list[DrawingSet]:
    """단지별 도면 자료를 단지 ID 순으로 읽는다. 없으면 빈 목록. 형식이 틀리거나 근거가 없으면 제작을 멈춘다."""
    region_dir = Path(region_dir)
    if (region_dir / OLD_DRAWINGS_FILE).exists():
        raise ValueError(f"{region_dir / OLD_DRAWINGS_FILE}: 단지마다 {DRAWINGS_DIR}/<단지 ID>.json 으로 옮겨야 함 (ADR-0031)")
    sets = [_load_site(p) for p in sorted((region_dir / DRAWINGS_DIR).glob("*.json"), key=lambda p: p.name)]
    for what, ids in (("건물 id", lambda ds: [b.bid for b in ds.buildings]),
                      ("바꿀 원자료 건물(replaces)", lambda ds: sorted({r for b in ds.buildings for r in b.replaces}))):
        owner: dict[str, str] = {}
        for ds in sets:
            for i in ids(ds):
                if i in owner:
                    raise ValueError(f"{what} {i} 가 두 단지({owner[i]}, {ds.site})에 있음")
                owner[i] = ds.site
    return sets


def _load_site(path: Path) -> DrawingSet:
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))

    def bad(msg: str):
        return ValueError(f"{path}: {msg}")

    if raw.get("kind") != "drawing-buildings":
        raise bad("kind 가 drawing-buildings 가 아님")
    if raw.get("basis") != "estimated":
        raise bad("도면에서 읽은 형태는 basis 'estimated' 여야 함 (AG-06)")
    docs = raw.get("documents") or []
    for d in docs:
        if not all(d.get(k) for k in ("id", "title", "file", "figure", "reads")):
            raise bad(f"근거 문서 {d.get('id')!r} 에 id·title·file·figure·reads 가 모두 있어야 함")
    doc_ids = [d["id"] for d in docs]
    if len(set(doc_ids)) != len(doc_ids):
        raise bad("근거 문서 id 가 겹침")

    fr = raw["frame"]
    frame = Frame(tuple(map(float, fr["anchorPx"])), tuple(map(float, fr["anchorLonLat"])),
                  float(fr["rotationDeg"]), float(fr["mPerPx"]))
    if not (frame.m_per_px > 0 and 124 < frame.anchor_lonlat[0] < 132 and 33 < frame.anchor_lonlat[1] < 39):
        raise bad("frame 의 축척은 0보다 크고 기준점은 우리나라 안이어야 함")

    def ring(name, pts) -> np.ndarray:
        poly = Polygon(pts) if len(pts) >= 3 else None
        if poly is None or not poly.is_valid or poly.area <= 0:
            raise bad(f"윤곽 {name} 이 올바른 다각형이 아님")
        # 화소 y 가 아래로 자라므로 화소에서 시계 방향 = 지도에서 반시계 방향
        return np.asarray(orient(poly, sign=-1.0).exterior.coords, dtype=np.float64)[:-1]

    outlines, curves = {}, {}
    for name, o in (raw.get("outlines") or {}).items():
        outlines[name] = ring(name, o["px"])
        if o.get("curve"):
            corners = {tuple(map(float, o["px"][i])) for i in o.get("corners") or ()}
            curves[name] = np.array([tuple(q) in corners for q in outlines[name].tolist()])
        elif o.get("corners"):
            raise bad(f"윤곽 {name} 의 corners 는 curve 와 함께 적어야 함")
    references = {name: ring(name, o["px"]) for name, o in (raw.get("references") or {}).items()}

    out, seen = [], set()
    for item in raw.get("buildings", []):
        bid = item.get("id")
        if not bid or bid in seen:
            raise bad(f"건물 id {bid!r} 가 없거나 두 번 있음")
        seen.add(bid)
        ev = tuple(item.get("evidence") or ())
        if not ev or any(e not in doc_ids for e in ev):
            raise bad(f"{bid} 의 근거(evidence)가 없거나 documents 에 없음 (CN-05)")
        info = item.get("info") or {}
        if set(info) - {*INFO_KEYS, "heightM"}:
            raise bad(f"{bid} 의 info 에 모르는 키 {sorted(set(info) - {*INFO_KEYS, 'heightM'})}")
        for k, v in info.items():
            if v.get("basis") not in ("source", "estimated") or v.get("value") is None:
                raise bad(f"{bid} 의 {k} 는 value 와 basis(source·estimated)가 있어야 함 (AG-06)")
        if "heightM" not in info:
            raise bad(f"{bid} 의 heightM 이 없음")
        parts = tuple(_part(bad, bid, p, outlines) for p in item.get("parts") or ())
        if not parts:
            raise bad(f"{bid} 에 부품(parts)이 없음")
        top = max(p.sections[-1].z for p in parts)
        if abs(top - float(info["heightM"]["value"])) > HEIGHT_TOLERANCE_M:
            raise bad(f"{bid} 의 높이 {info['heightM']['value']} m 와 가장 높은 부품 {top:g} m 가 다름")
        out.append(DrawingBuilding(bid=str(bid), info={k: info[k] for k in INFO_KEYS if k in info}, height=info["heightM"],
                                   evidence=ev, replaces=tuple(map(str, item.get("replaces") or ())), parts=parts,
                                   note=item.get("note")))
    return DrawingSet(site=path.stem, file=f"{DRAWINGS_DIR}/{path.name}", source=str(raw["source"]), observed_at=str(raw["observedAt"]), documents=docs, frame=frame,
                      outlines=outlines, curves=curves, buildings=out, references=references,
                      file_hash=hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())


def _rgb(bad, where: str, v) -> tuple[int, int, int]:
    if not (isinstance(v, str) and len(v) == 7 and v[0] == "#"):
        raise bad(f"{where} 의 색 {v!r} 는 #rrggbb 가 아님")
    return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))


def _part(bad, bid: str, p: dict, outlines: dict) -> Part:
    where = f"{bid}/{p.get('id')}"
    raw = p.get("sections")
    if raw is None:  # 곧은 기둥: outline + z [바닥, 윗면]
        raw = [{"z": z, "outline": p["outline"]} for z in p["z"]]
    sections = []
    for s in raw:
        for k in ("outline", "toOutline"):
            if s.get(k) is not None and s[k] not in outlines:
                raise bad(f"{where} 의 윤곽 {s[k]!r} 이 outlines 에 없음")
        sec = Section(z=float(s["z"]), outline=s["outline"], to_outline=s.get("toOutline"), mix=float(s.get("mix", 0.0)),
                      scale=float(s.get("scale", 1.0)), inset=float(s.get("insetM", 0.0)))
        if not (0.0 <= sec.mix <= 1.0 and sec.scale > 0):
            raise bad(f"{where} 의 단면 값(mix 0~1, scale > 0)이 틀림")
        sections.append(sec)
    zs = [s.z for s in sections]
    if len(zs) < 2 or any(b <= a for a, b in zip(zs, zs[1:])) or zs[0] < 0:
        raise bad(f"{where} 의 단면은 둘 이상이고 높이가 0부터 차례로 커져야 함")
    bands = []
    for b in p.get("bands") or [{"toZ": zs[-1], "color": p.get("color")}]:
        w = b.get("windows")
        win = None
        if w is not None:
            win = Windows(style=w["style"], rows=int(w["rows"]), floor_h=float(w["floorHeightM"]), bay=float(w["bayM"]),
                          base_z=float(w.get("baseZ", 0.0)), within=tuple(map(float, w["withinPx"])) if w.get("withinPx") else None)
            if win.style not in FACADE_STYLES or not 1 <= win.rows <= 255 or min(win.floor_h, win.bay) <= 0:
                raise bad(f"{where} 의 창 값이 틀림 (style {FACADE_STYLES}, rows 1~255)")
        bands.append(Band(top=float(b["toZ"]), color=_rgb(bad, where, b.get("color")), windows=win))
    tops = [b.top for b in bands]
    if any(b <= a for a, b in zip([zs[0], *tops], tops)) or tops[-1] != zs[-1]:
        raise bad(f"{where} 의 벽 띠(bands)는 아래에서 위로 차례이고 마지막이 부품 윗면과 같아야 함")
    roof = p.get("roof") or {}
    parapet = float(roof.get("parapetM", 0.0))
    floor_z = float(roof.get("floorZ", zs[-1]))
    if parapet < 0 or not zs[0] < floor_z <= zs[-1] or (parapet == 0) != (floor_z == zs[-1]):
        raise bad(f"{where} 의 난간은 두께(parapetM)와 윗면보다 낮은 옥상 바닥(floorZ)을 함께 적어야 함")
    seam = None
    if p.get("seam") is not None:
        s = p["seam"]
        widths = tuple((float(z), float(w)) for z, w in s["widthM"])
        seam = Seam(line=tuple(tuple(map(float, q)) for q in s["linePx"]), widths=widths, depth=float(s["depthM"]),
                    split_z=float(s["splitZ"]) if s.get("splitZ") is not None else None, color=_rgb(bad, where, s.get("color")))
        if min(w for _, w in widths) <= 0 or seam.depth <= 0 or len(seam.line) != 2:
            raise bad(f"{where} 의 이음 홈 값이 틀림")
        if seam.split_z is not None and seam.split_z not in zs:
            raise bad(f"{where} 의 splitZ 는 단면 높이 가운데 하나여야 함")
        if parapet:
            raise bad(f"{where} 는 이음 홈과 난간을 함께 적을 수 없음")
    return Part(pid=str(p.get("id")), sections=tuple(sections), bands=tuple(bands),
                roof_color=_rgb(bad, where, roof.get("color", "#b9bcbf")), parapet=parapet, floor_z=floor_z,
                underside=bool(p.get("underside", False)), seam=seam)


# --- 고리(윤곽) 계산. 고리는 (N,2), 반시계, 끝점을 되풀이하지 않는다 ---

def _lengths(ring: np.ndarray) -> np.ndarray:
    return np.hypot(*(np.roll(ring, -1, axis=0) - ring).T)


def _curve(ring: np.ndarray, counts: np.ndarray, corner: np.ndarray) -> np.ndarray:
    """닫힌 구심 Catmull-Rom 곡선: 변 i 를 counts[i] 조각으로. 모든 점을 지나고, 모서리에서는 꺾인다."""
    n = len(ring)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = (ring[(i + k) % n] for k in (-1, 0, 1, 2))
        if corner[i]:
            p0 = 2 * p1 - p2
        if corner[(i + 1) % n]:
            p3 = 2 * p2 - p1
        t = np.cumsum([0.0] + [max(math.sqrt(math.hypot(*(b - a))), 1e-6) for a, b in ((p0, p1), (p1, p2), (p2, p3))])
        u = t[1] + (t[2] - t[1]) * (np.arange(counts[i]) / counts[i])[:, None]
        a1 = (t[1] - u) / (t[1] - t[0]) * p0 + (u - t[0]) / (t[1] - t[0]) * p1
        a2 = (t[2] - u) / (t[2] - t[1]) * p1 + (u - t[1]) / (t[2] - t[1]) * p2
        a3 = (t[3] - u) / (t[3] - t[2]) * p2 + (u - t[2]) / (t[3] - t[2]) * p3
        b1 = (t[2] - u) / (t[2] - t[0]) * a1 + (u - t[0]) / (t[2] - t[0]) * a2
        b2 = (t[3] - u) / (t[3] - t[1]) * a2 + (u - t[1]) / (t[3] - t[1]) * a3
        out.append((t[2] - u) / (t[2] - t[1]) * b1 + (u - t[1]) / (t[2] - t[1]) * b2)
    return np.vstack(out)


def _by_length(line: np.ndarray, n: int, closed: bool) -> np.ndarray:
    """선을 길이로 고르게 나눈 n 점 (닫힌 고리는 끝점을 되풀이하지 않는다)."""
    pts = np.vstack([line, line[:1]]) if closed else line
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    at = np.linspace(0.0, s[-1], n, endpoint=not closed)
    return np.column_stack([np.interp(at, s, pts[:, 0]), np.interp(at, s, pts[:, 1])])


def _by_angle(ring: np.ndarray, n: int, name: str) -> np.ndarray:
    """중심에서 본 각도로 고르게 잰 n 점 (동쪽부터 반시계). 중심에서 모든 변이 보이는 윤곽이어야 한다."""
    c = np.asarray(Polygon(ring).centroid.coords[0])
    dense = _by_length(ring, max(n * 8, 512), closed=True) - c
    ang = np.unwrap(np.arctan2(dense[:, 1], dense[:, 0]))
    if np.any(np.diff(ang) <= 0):
        raise ValueError(f"윤곽 {name} 은 중심에서 보이지 않는 변이 있어 다른 윤곽과 이을 수 없음")
    r = np.hypot(dense[:, 0], dense[:, 1])
    th = np.arange(n) * 2 * math.pi / n
    start = ang[0]
    q = start + np.mod(th - start, 2 * math.pi)
    rr = np.interp(q, np.append(ang, ang[0] + 2 * math.pi), np.append(r, r[0]))
    return c + np.column_stack([np.cos(th), np.sin(th)]) * rr[:, None]


def _inset(ring: np.ndarray, dist: float) -> np.ndarray:
    """꼭짓점 수를 지키며 변을 안쪽으로 dist 만큼 물린다 (음수면 밖으로)."""
    if dist == 0:
        return ring
    d = np.roll(ring, -1, axis=0) - ring
    nxt = np.column_stack([-d[:, 1], d[:, 0]]) / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]  # 안쪽 법선
    prev = np.roll(nxt, 1, axis=0)
    m = (prev + nxt) / np.maximum(1.0 + (prev * nxt).sum(axis=1), 2.0 / MITRE_LIMIT ** 2)[:, None]
    return ring + m * dist


# --- 부품 메시 ---

class _PartRings:
    """부품의 높이별 고리 (지역 좌표)."""

    def __init__(self, part: Part, ds: DrawingSet, local: dict[str, np.ndarray], anchor: np.ndarray):
        self.part, self.anchor = part, anchor
        names = sorted({n for s in part.sections for n in (s.outline, s.to_outline) if n})
        rings = {n: local[n] for n in names}
        curved = [n for n in names if n in ds.curves]
        bays = [b.windows.bay for b in part.bands if b.windows]
        facet = max(1, round(FACET_M / min(bays))) * min(bays) if bays else FACET_M
        if len({len(r) for r in rings.values()}) > 1:  # 꼭짓점 수가 다른 두 윤곽: 각도로 다시 잰다
            for k in curved:
                rings[k] = _curve(rings[k], np.ceil(_lengths(rings[k]) / CURVE_STEP_M).astype(int).clip(1), ds.curves[k])
            n = max(8, round(max(_lengths(r).sum() for r in rings.values()) / facet))
            rings = {k: _by_angle(r, n, k) for k, r in rings.items()}
        elif curved:
            corner = ds.curves[curved[0]]
            if len(curved) != len(names) or any((ds.curves[k] != corner).any() for k in curved):
                raise ValueError(f"부품 {part.pid}: 함께 쓰는 윤곽은 곡선·모서리가 같은 차례여야 함")
            counts = np.rint(np.max([_lengths(r) for r in rings.values()], axis=0) / facet).astype(int).clip(1)
            counts[corner & np.roll(corner, -1)] = 1  # 모서리끼리 이은 곧은 변
            rings = {k: _curve(r, counts, corner) for k, r in rings.items()}
        self.rings = rings
        self.levels = [(s.z, self._section(s)) for s in part.sections]

    def _section(self, s: Section) -> np.ndarray:
        r = self.rings[s.outline]
        if s.to_outline:
            r = r * (1.0 - s.mix) + self.rings[s.to_outline] * s.mix
        if s.scale != 1.0:
            r = self.anchor + (r - self.anchor) * s.scale
        return _inset(r, s.inset)

    def at(self, z: float) -> np.ndarray:
        for (z0, r0), (z1, r1) in zip(self.levels, self.levels[1:]):
            if z <= z1:
                t = (z - z0) / (z1 - z0)
                return r0 * (1.0 - t) + r1 * t
        return self.levels[-1][1]


def _seam_halves(ring: np.ndarray, c: np.ndarray, u: np.ndarray, width: float) -> tuple[np.ndarray, np.ndarray]:
    """이음 홈 양쪽의 고리 조각(길이로 고르게 나눈 SEAM_CHAIN 점). u 의 왼쪽 조각, 오른쪽 조각 — 둘 다 반시계로 이어진다."""
    w = np.array([-u[1], u[0]])
    halves = []
    for side in (1.0, -1.0):
        s = side * ((ring - c) @ w) - width / 2
        n = len(ring)
        starts = [i for i in range(n) if s[i] < 0 <= s[(i + 1) % n]]
        if len(starts) != 1:
            raise ValueError("이음 홈이 윤곽을 두 조각으로 나누지 못함")
        i = starts[0]
        pts = [ring[i] + (ring[(i + 1) % n] - ring[i]) * (s[i] / (s[i] - s[(i + 1) % n]))]
        j = (i + 1) % n
        while s[j] >= 0:
            pts.append(ring[j])
            j = (j + 1) % n
        a = (j - 1) % n
        pts.append(ring[a] + (ring[j] - ring[a]) * (s[a] / (s[a] - s[j])))
        halves.append(_by_length(np.array(pts), SEAM_CHAIN, False))
    return halves[0], halves[1]


def _grooved(ring, c, u, width, depth) -> tuple[np.ndarray, np.ndarray]:
    """홈이 파인 고리와 변마다 홈인지."""
    left, right = _seam_halves(ring, c, u, width)
    pts, groove = [], []
    for chain, nxt in ((left, right), (right, left)):
        inward = u if (chain[-1] - c) @ u < 0 else -u  # 홈 입구에서 가운데로 들어가는 쪽
        pts += [*chain, chain[-1] + inward * depth, nxt[0] + inward * depth]
        groove += [False] * (len(chain) - 1) + [True] * 3
    return np.array(pts), np.array(groove)


def _walls(r0, r1, z0, z1, win: Windows | None, cells, ground: float):
    """두 고리를 잇는 벽 (정점 4개씩). 법선은 면마다 하나. cells 는 변마다 창 칸 수(0 이면 민 벽)."""
    a0, b0 = r0, np.roll(r0, -1, axis=0)
    a1, b1 = r1, np.roll(r1, -1, axis=0)
    m = len(r0)
    v = np.empty((m * 4, 3))
    for k, (p, z) in enumerate(((a0, z0), (b0, z0), (b1, z1), (a1, z1))):
        v[k::4] = np.column_stack([p, np.full(m, ground + z)])
    n = np.cross(v[2::4] - v[0::4], v[3::4] - v[1::4])
    size = np.linalg.norm(n, axis=1)
    keep = size > 1e-9
    n = n / np.maximum(size, 1e-9)[:, None]
    wall = np.zeros((m * 4, 2), dtype=np.float32)
    code = np.zeros((m * 4, 4), dtype=np.uint8)
    on = np.zeros(m, dtype=bool)
    if win is not None:
        on = cells > 0
        end = np.cumsum(cells)
        u0, u1 = np.where(on, end - cells, 0), np.where(on, end, 0)
        for k, (u, z) in enumerate(((u0, z0), (u1, z0), (u1, z1), (u0, z1))):
            wall[k::4] = np.column_stack([u, np.full(m, (z - win.base_z) / win.floor_h)])
        code[:, 0] = FACADE_STYLES.index(win.style) + 1
        code[:, 1] = win.rows
    code[:, 2] = np.repeat(np.where(on, WALL_WINDOWS, WALL_BLANK), 4)
    sel = np.repeat(keep, 4)
    base = np.arange(int(keep.sum())) * 4
    tris = np.column_stack([base, base + 1, base + 2, base, base + 2, base + 3]).reshape(-1)
    return v[sel], np.repeat(n, 4, axis=0)[sel], tris, wall[sel], code[sel], np.zeros(int(sel.sum()), dtype=np.uint16)


def _cap(ring: np.ndarray, z: float, hole: np.ndarray | None = None, down: bool = False):
    v, n, t = _roof(Polygon(ring, [hole] if hole is not None else None), z)
    return _flat_attrs(v, -n, t.reshape(-1, 3)[:, ::-1].reshape(-1)) if down else _flat_attrs(v, n, t)


def part_meshes(part: Part, ds: DrawingSet, local: dict[str, np.ndarray], anchor: np.ndarray, ground: float,
                base_z: float) -> list[tuple[tuple, tuple[int, int, int]]]:
    """부품 하나의 (메시, 색) 조각들. ground: 1층 바닥의 지역 높이, base_z: 땅에 닿는 부품을 내릴 높이."""
    rings = _PartRings(part, ds, local, anchor)
    lo, hi = part.sections[0].z, part.sections[-1].z
    zs = sorted({s.z for s in part.sections} | {b.top for b in part.bands})
    out: list[tuple[tuple, tuple[int, int, int]]] = []

    def band_of(z):
        return next(b for b in part.bands if z < b.top)

    def cell_counts(ring, win: Windows | None, blank=None):
        if win is None:
            return None
        nxt = np.roll(ring, -1, axis=0)
        cells = np.rint(np.hypot(*(nxt - ring).T) / win.bay).astype(np.int64)
        if blank is not None:
            cells[blank] = 0
        if win.within is not None:
            x0, y0, x1, y1 = win.within
            box = Polygon(_local_px(ds, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]), anchor))
            mid = (ring + nxt) / 2
            cells[~shapely.contains_xy(box, mid[:, 0], mid[:, 1])] = 0
        return cells

    def solid(shape, a: float, b: float, chain=None):
        """높이 a~b 의 벽. shape(z) → (고리, 홈인 변 또는 None). 창 칸 수는 맨 아래 고리에서 정해 위로 이어진다."""
        levels = [z for z in zs if a <= z <= b]
        first, groove = shape(levels[0])
        for z0, z1 in zip(levels, levels[1:]):
            band = band_of(z0)
            r0, r1 = shape(z0)[0], shape(z1)[0]
            mesh = _walls(r0, r1, z0, z1, band.windows, cell_counts(first, band.windows, groove), ground)
            if groove is None or not groove.any():
                out.append((mesh, band.color))
                continue
            for pick, color in ((~groove, band.color), (groove, part.seam.color)):
                out.append((_select(mesh, pick), color))

    if lo == 0.0 and base_z < ground:  # 비탈: 1층 바닥 아래를 가장 낮은 지면까지 같은 윤곽으로 채운다
        r = rings.at(0.0)
        out.append((_walls(r, r, base_z - ground, 0.0, None, None, ground), part.bands[0].color))

    seam = part.seam
    if seam is None:
        solid(lambda z: (rings.at(z), None), lo, hi)
        top = rings.at(hi)
        if part.parapet:
            inner = _inset(top, part.parapet)
            if not Polygon(top).contains(Polygon(inner)):
                raise ValueError(f"{part.pid}: 난간 두께가 윤곽에 비해 너무 두꺼움")
            out.append((_cap(top, ground + hi, hole=inner), part.bands[-1].color))
            out.append((_walls(inner[::-1], inner[::-1], part.floor_z, hi, None, None, ground), part.bands[-1].color))
            out.append((_cap(inner, ground + part.floor_z), part.roof_color))
        else:
            out.append((_cap(top, ground + hi), part.roof_color))
    else:
        line = _local_px(ds, np.array(seam.line), anchor)
        c = line.mean(axis=0)
        u = (line[1] - line[0]) / np.hypot(*(line[1] - line[0]))
        wz, ww = np.array(seam.widths).T
        split = seam.split_z if seam.split_z is not None else hi
        solid(lambda z: _grooved(rings.at(z), c, u, float(np.interp(z, wz, ww)), seam.depth), lo, split)
        out.append((_cap(_grooved(rings.at(split), c, u, float(np.interp(split, wz, ww)), seam.depth)[0],
                         ground + split), part.roof_color))
        if split < hi:
            for k in (0, 1):
                def half(z, k=k):
                    chain = _seam_halves(rings.at(z), c, u, float(np.interp(z, wz, ww)))[k]
                    return chain, np.arange(len(chain)) == len(chain) - 1  # 닫는 변 = 갈라진 안쪽 벽
                solid(half, split, hi)
                out.append((_cap(half(hi)[0], ground + hi), part.roof_color))
    if part.underside:
        out.append((_cap(rings.at(lo), ground + lo, down=True), part.bands[0].color))
    return out


def _select(mesh, pick: np.ndarray):
    """벽 메시에서 고른 변만 (변마다 정점 4개)."""
    v, n, _, w, c, lb = mesh
    if len(v) != 4 * len(pick):
        raise ValueError("이음 홈 벽에 넓이가 없는 변이 있음")
    sel = np.repeat(pick, 4)
    base = np.arange(int(pick.sum())) * 4
    tris = np.column_stack([base, base + 1, base + 2, base, base + 2, base + 3]).reshape(-1)
    return v[sel], n[sel], tris, w[sel], c[sel], lb[sel]


def _local_px(ds: DrawingSet, px: np.ndarray, anchor: np.ndarray) -> np.ndarray:
    """화소 → 지역 좌표. anchor 는 기준점의 지역 좌표."""
    return ds.frame.to_5179(px) - ds.frame.anchor_5179() + anchor


def _ground_site(ds: DrawingSet, origin: tuple[float, float], sample_local):
    """단지를 지도에 놓는다: (기준점, 윤곽의 지역 좌표, 건물별 1층 윤곽, 1층 바닥 높이, 벽을 내릴 높이).

    1층 바닥 높이는 단지마다 땅에 닿는 모든 부품의 윤곽 꼭짓점 지면 높이의 중앙값 하나로 맞춘다 — 도면의 높이가 한 기준
    (1층 바닥)에서 잰 값이고, 건물을 잇는 통로가 어긋나지 않아야 하기 때문이다. 지형 높이는 읽기만 한다(ADR-0018).
    """
    anchor = ds.frame.anchor_5179() - np.asarray(origin)
    local = {k: _local_px(ds, v, anchor) for k, v in sorted(ds.outlines.items())}

    grounded: dict[str, object] = {}
    for d in ds.buildings:
        rings = [_PartRings(p, ds, local, anchor).at(0.0) for p in d.parts if p.sections[0].z == 0.0]
        if not rings:
            raise ValueError(f"도면 건물 {d.bid}: 땅에 닿는 부품이 없음")
        fp = shapely.union_all([Polygon(r) for r in rings])
        if fp.geom_type != "Polygon":  # 읽은 윤곽 사이의 틈 (도면 선 굵기 안쪽)
            fp = fp.buffer(0.5, join_style="mitre").buffer(-0.5, join_style="mitre")
        if fp.geom_type != "Polygon":
            raise ValueError(f"도면 건물 {d.bid}: 땅에 닿는 윤곽이 한 덩이가 아님 — 건물을 나눠 적어야 함")
        grounded[d.bid] = orient(Polygon(fp.exterior), sign=1.0)
    pts = np.vstack([np.asarray(g.exterior.coords)[:-1] for g in grounded.values()]) if grounded else np.zeros((0, 2))
    z = np.asarray(sample_local(pts[:, 0], pts[:, 1])) if len(pts) else np.zeros(1)
    ground = float(np.median(z))
    return anchor, local, grounded, ground, float(np.min(z)) - BASE_BELOW_M


def apply_drawings(buildings: list[Building], sets: list[DrawingSet], origin: tuple[float, float], sample_local) -> dict:
    """단지마다 도면 건물을 더하고, 바꾸기로 적은 원자료 건물을 뺀다. 보고서 항목을 돌려준다."""
    if not sets:
        return {"available": False}
    placed = [(ds, *_ground_site(ds, origin, sample_local)) for ds in sets]
    footprints = [(ds.site, bid, g) for ds, _, _, grounded, _, _ in placed for bid, g in grounded.items()]

    drop = {r for ds in sets for d in ds.buildings for r in d.replaces}
    present = {b.key for b in buildings}
    clash = present & {bid for _, bid, _ in footprints}
    if clash:
        raise ValueError(f"도면 건물 id 가 원자료 건물과 같음: {sorted(clash)}")
    buildings[:] = [b for b in buildings if b.key not in drop]
    all_new = shapely.union_all([g for _, _, g in footprints]) if footprints else Polygon()
    overlaps = []
    for b in buildings:
        share = b.footprint.intersection(all_new).area / b.footprint.area
        if share > OVERLAP_REPORT:
            overlaps.append({"id": b.key, "share": round(share, 2)})
    between = []  # 다른 단지의 도면 건물끼리 겹침 (같은 건물을 두 번 적었거나 배치도를 잘못 맞춤)
    for i, (sa, a, ga) in enumerate(footprints):
        for sb, b, gb in footprints[i + 1:]:
            if sa != sb and (share := ga.intersection(gb).area / min(ga.area, gb.area)) > OVERLAP_REPORT:
                between.append({"ids": [a, b], "sites": [sa, sb], "share": round(share, 2)})

    drawn = []
    for ds, d, anchor, local, grounded, ground, base_z in (
            (ds, d, *rest) for ds, *rest in placed for d in ds.buildings):
        fp = grounded[d.bid]
        solid = [m for p in d.parts for m in part_meshes(p, ds, local, anchor, ground, base_z)]
        note = d.height.get("note")
        shape_note = (f"도면 {len(d.evidence)}건({', '.join(d.evidence)})에서 읽은 모양(추정값), 읽은 날 {ds.observed_at}"
                      f", 기준면: 1층 바닥 = 외곽 지면 높이 중앙값 (ADR-0031)")
        info = {"id": d.bid, **{k: _valued(d.info.get(k), ds.source) for k in INFO_KEYS},
                "heightM": {**_valued(d.height, ds.source), "note": f"{note}; {shape_note}" if note else shape_note},
                "tenants": dict(MISSING),
                "entrances": {**MISSING, "note": "도면에서 출입구를 읽지 않음"},
                "facade": {**MISSING, "note": "창 배열은 도면 입면에서 읽거나, 입면도에 없는 면은 3D 지도를 참고한 추정값 (ADR-0031)"}}
        order = ("id", "name", "use", "floors", "heightM", "tenants", "address", "entrances", "facade")
        buildings.append(Building(
            key=d.bid, footprint=fp, info={k: info[k] for k in order}, base_z=base_z,
            top_z=ground + float(d.height["value"]), color=d.parts[0].bands[0].color,
            height_kind="source" if d.height["basis"] == "source" else "drawing", solid=solid))
        drawn.append({"id": d.bid, "site": ds.site, "heightM": d.height["value"], "parts": len(d.parts),
                      "evidence": list(d.evidence), "footprintM2": round(fp.area, 1), **({"note": d.note} if d.note else {})})
    buildings.sort(key=lambda b: b.key)
    return {"available": True, "algorithm": DRAWINGS_ALGORITHM,
            "sites": [{"id": ds.site, "file": ds.file, "source": ds.source, "observedAt": ds.observed_at,
                       "groundM": round(ground, 2), "documents": ds.documents} for ds, _, _, _, ground, _ in placed],
            "drawn": drawn, "replaced": sorted(drop & present), "replaceNotFound": sorted(drop - present),
            "overlapNotReplaced": overlaps, "overlapBetweenSites": between}


def drawings_estimate(report: dict) -> str:
    """제작 보고서의 추정 항목 문구."""
    extra = report["overlapNotReplaced"]
    sites = ", ".join(f"{s['id']} {s['observedAt']}" for s in report["sites"])
    return (f"도면 기반 건물: 단지 {len(report['sites'])}곳의 도면 자료({DRAWINGS_DIR}/, 읽은 날: {sites})로 {len(report['drawn'])}동의 모양을 공개 문서의"
            " 배치도·입면도·단면도에서 읽어 그림 — 윤곽·높이별 폭은 그림에서 잰 추정값(그림 화소와 선 굵기만큼 어긋날 수 있음),"
            " 단면 사이는 곧게 이음, 색·창 간격은 비슷하게 고른 것 (ADR-0031)."
            f" 원자료 건물 {len(report['replaced'])}동을 바꿈"
            + (f". 겹치는데 바꾸기로 적지 않은 원자료 건물 {len(extra)}동은 보고서 참고" if extra else ""))


def _valued(v: dict | None, source: str) -> dict:
    return {"source": source, **v} if v else dict(MISSING)
