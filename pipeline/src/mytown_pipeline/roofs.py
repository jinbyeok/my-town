"""건물 지붕 형태 보정 (ADR-0023, DR-03-2).

지붕 형태는 원자료(도로명주소 건물 도형, 건축물대장)에 없다. 운영자가 허용한 자료를 열람해 관찰한 형태를
지역별 보정 자료 `regions/<동>/corrections/building-forms.json` 에 건물 ID 별로 적고, 제작 때마다 다시 적용한다
(원자료와 분리, AG-05). 보정 자료에는 출처·관찰일이 있고, 지붕 값은 모두 추정값(estimated)이다.

모양은 건물 도형의 최소 외접 사각형(긴 변 = 긴 축) 위에서 정한다. 사각형 변까지 거리를 d 라 하면
- hip(모임지붕): 네 변, gable(맞배지붕): 긴 두 변(마루가 긴 축과 나란함, ridge 'short' 이면 짧은 두 변).
- 높이 = 처마 + 기울기 × min(d, 경사 폭). 경사 폭(run)을 넘는 가운데는 평평하다(hip-flat-top).
- pitched-band: 평지붕 둘레의 경사 장식 띠. 띠 안쪽 평지붕은 띠 꼭대기보다 drop 만큼 낮다.
건물 최고점(마루·띠 꼭대기) = 건물 높이(heightM), 처마 = 건물 높이 − rise. 높이 값은 바꾸지 않는다.
면이 모두 평면이므로 사각형을 면별 볼록 영역으로 나눠, 도형과 겹친 조각을 삼각형으로 나눈다.
외벽 윗선은 같은 높이 함수를 따른다(면이 바뀌는 곳에 꼭짓점을 넣음) — 박공 벽이 생긴다.

외관 보정(ADR-0023): 같은 항목에 복도식 공동주택의 복도 쪽(corridor, 방위)과 관찰한 색(colors: 외벽·경사 지붕·평평한
지붕면, #rrggbb)을 적을 수 있다. 화면 표현용 추정값이며 형태와 함께 건물 정보 form 에 남는다.
창 배열 보정(ADR-0023): 계단식 공동주택의 뒷면 방위(rear, 작은 창)와 발코니 면의 세대 벽기둥(balconyPiers)도 적을 수 있다.
창이 보이는 면(ADR-0028): 아파트가 아닌 건물(상가·유치원·관리동 등)은 창이 보이는 면의 방위 목록(windows, 여덟 갈래)과
가장 가까운 창 양식(windowStyle)·1층 상점 유리면(storefront)을 적는다. 그 면에만 창을 그린다.
뚫린 마당(ADR-0023 7장): 경기장 그라운드·중정처럼 건물 도형 안에 있지만 지붕이 없는 곳(voids, EPSG:5179 다각형)을
도형에서 뺀다. 원자료 도형이 관람석 바깥선까지 한 덩이로 그려진 경기장이 상자로 서는 것을 막는다.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

import mapbox_earcut as earcut
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

FORMS_FILE = "corrections/building-forms.json"
SHAPES = ("flat", "hip", "gable", "hip-flat-top", "pitched-band")
DEFAULT_PITCH_DEG = 20.0  # rise 를 재지 못했을 때의 지붕 기울기 (재어 본 구미동 빌라 모임지붕 약 15~30°)
DEFAULT_RUN_M = {"hip-flat-top": 3.0, "pitched-band": 2.5}  # 경사면 수평 폭
DEFAULT_RISE_M = {"pitched-band": 3.0}
DEFAULT_DROP_M = 1.5  # pitched-band: 띠 꼭대기에서 안쪽 평지붕까지
MAX_RISE_RATIO = 0.45  # rise 는 건물 높이의 이 비율까지 (처마가 너무 낮아지지 않게)
MIN_RISE_M = 0.3
VOID_TOL_M = 1.0  # 뚫린 마당이 건물 도형 밖으로 이만큼까지 나가도 받는다 (짚은 점 오차)
MIN_VOID_LEFT = 0.1  # 마당을 뺀 뒤 남는 도형이 원래 면적의 이 비율보다 작으면 빼지 않는다
MIN_FILL = 0.7  # 도형 면적 ÷ 최소 외접 사각형 면적이 이보다 작으면(ㄱ·ㄷ자 등) 경사 지붕을 만들지 않는다
EPS = 1e-9
# 복도 쪽 방위 → EPSG:5179 단위 벡터 (도북 기준, 이 지역에서 진북과 1° 안쪽)
COMPASS = {"north": (0.0, 1.0), "south": (0.0, -1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
# 창이 보이는 면의 방위 (ADR-0028): 여덟 갈래. 45° 기운 건물의 면을 하나씩 가리킬 수 있다
_D = math.sqrt(0.5)
COMPASS8 = {**COMPASS, "northeast": (_D, _D), "southeast": (_D, -_D), "southwest": (-_D, -_D), "northwest": (-_D, _D)}
WINDOW_STYLES = ("apartment", "house", "shop", "office", "generic")  # buildings.FACADE_STYLES 와 같은 값
COLOR_KEYS = {"wall": "wall", "roof": "roof", "roofTop": "roof_top"}  # 보정 자료 키 → Appearance 필드


@dataclass(frozen=True)
class Appearance:
    """관찰한 외관 (ADR-0023). 색은 (r, g, b), 없으면 용도별 기본색."""
    corridor: str | None = None  # 복도식 공동주택의 복도 쪽 방위 (COMPASS 키)
    wall: tuple[int, int, int] | None = None
    roof: tuple[int, int, int] | None = None  # 경사 지붕면 (pitched-band 띠 안쪽 벽 포함)
    roof_top: tuple[int, int, int] | None = None  # 평평한 지붕면
    rear: str | None = None  # 계단식 공동주택의 뒷면 방위 (COMPASS 키) — 작은 창 (ADR-0023)
    piers: bool = False  # 발코니 면을 세대마다 벽기둥으로 나눔 (ADR-0023)
    faces: tuple[str, ...] = ()  # 창이 보이는 면의 방위 (COMPASS8 키, ADR-0028) — 아파트가 아닌 건물
    style: str | None = None  # 관찰한 모습에 가장 가까운 창 양식 (WINDOW_STYLES, ADR-0028). 없으면 주용도 기준
    storefront: bool | None = None  # 1층 상점 유리면이 보이는지 (ADR-0028). 없으면 주용도 기준

    def value(self) -> dict:
        """건물 정보 form 값에 더할 항목 (packages/schema BuildingFormInfo corridor·colors·rear·balconyPiers).

        창이 보이는 면(faces·style·storefront)은 넣지 않는다 — 형식을 바꾸지 않고 건물 정보 note 에만 남긴다 (ADR-0028).
        """
        v: dict = {}
        if self.corridor:
            v["corridor"] = self.corridor
        if self.rear:
            v["rear"] = self.rear
        if self.piers:
            v["balconyPiers"] = True
        colors = {k: "#%02x%02x%02x" % getattr(self, f) for k, f in COLOR_KEYS.items() if getattr(self, f)}
        if colors:
            v["colors"] = colors
        return v


@dataclass(frozen=True)
class RoofForm:
    """보정 자료 한 항목 (관찰값). 빠진 치수는 제작 때 기본값으로 정한다."""
    shape: str
    rise: float | None = None
    run: float | None = None
    drop: float | None = None
    ridge: str = "long"
    appearance: Appearance | None = None
    voids: tuple = ()  # 뚫린 마당 다각형들 (EPSG:5179 꼭짓점 튜플)


@dataclass(frozen=True)
class FormSet:
    source: str
    observed_at: str
    forms: dict[str, RoofForm]
    file_hash: str
    unresolved: int  # 건물 ID 를 아직 모르는 관찰 수 (적용하지 않음)

    def report(self) -> dict:
        return {"file": FORMS_FILE, "source": self.source, "observedAt": self.observed_at,
                "items": len(self.forms), "withoutBuildingId": self.unresolved}


def load_forms(region_dir: Path) -> FormSet | None:
    """지역 보정 자료를 읽는다. 없으면 None. 형식이 틀리면 제작을 멈춘다(틀린 항목을 조용히 빼지 않음)."""
    path = Path(region_dir) / FORMS_FILE
    if not path.exists():
        return None
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    if raw.get("kind") != "building-forms":
        raise ValueError(f"{path}: kind 가 building-forms 가 아님")
    if raw.get("basis") != "estimated":
        raise ValueError(f"{path}: 관찰로 정한 지붕 형태는 basis 'estimated' 여야 함 (AG-06)")
    forms: dict[str, RoofForm] = {}
    unresolved = 0
    if any(item.get("voids") for item in raw.get("items", [])) and raw.get("crs") != "EPSG:5179":
        raise ValueError(f"{path}: 뚫린 마당(voids)을 적으려면 crs 가 EPSG:5179 여야 함")
    for item in raw.get("items", []):
        bid = item.get("id")
        if not bid:
            unresolved += 1
            continue
        shape = item.get("roof")
        if shape not in SHAPES:
            raise ValueError(f"{path}: {bid} 의 지붕 종류 {shape!r} 는 {SHAPES} 가 아님")
        if bid in forms:
            raise ValueError(f"{path}: 건물 {bid} 가 두 번 있음")
        ridge = item.get("ridge", "long")
        if ridge not in ("long", "short"):
            raise ValueError(f"{path}: {bid} 의 ridge {ridge!r} 는 long·short 가 아님")
        forms[str(bid)] = RoofForm(shape=shape, rise=_pos(path, bid, item.get("riseM")),
                                   run=_pos(path, bid, item.get("runM")), drop=_pos(path, bid, item.get("dropM")),
                                   ridge=ridge, appearance=_appearance(path, bid, item),
                                   voids=_voids(path, bid, item.get("voids") or []))
    return FormSet(source=str(raw["source"]), observed_at=str(raw["observedAt"]), forms=forms,
                   file_hash=hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest(), unresolved=unresolved)


def _appearance(path, bid, item: dict) -> Appearance | None:
    corridor = item.get("corridor")
    if corridor is not None and corridor not in COMPASS:
        raise ValueError(f"{path}: {bid} 의 corridor {corridor!r} 는 {tuple(COMPASS)} 가 아님")
    colors = item.get("colors") or {}
    unknown = set(colors) - set(COLOR_KEYS)
    if unknown:
        raise ValueError(f"{path}: {bid} 의 colors 에 모르는 키 {sorted(unknown)} (가능: {sorted(COLOR_KEYS)})")
    rgb = {COLOR_KEYS[k]: _rgb(path, bid, v) for k, v in colors.items()}
    rear = item.get("rear")
    if rear is not None and rear not in COMPASS:
        raise ValueError(f"{path}: {bid} 의 rear {rear!r} 는 {tuple(COMPASS)} 가 아님")
    if rear is not None and corridor is not None:
        raise ValueError(f"{path}: {bid} 는 복도식(corridor)과 계단식 뒷면(rear)을 함께 적을 수 없음")
    piers = item.get("balconyPiers", False)
    if not isinstance(piers, bool):
        raise ValueError(f"{path}: {bid} 의 balconyPiers 는 true·false")
    faces, style, storefront = _window_faces(path, bid, item, corridor is not None or rear is not None or piers)
    if corridor is None and not rgb and rear is None and not piers and not faces:
        return None
    return Appearance(corridor=corridor, rear=rear, piers=piers, faces=faces, style=style, storefront=storefront, **rgb)


def _window_faces(path, bid, item: dict, apartment_values: bool) -> tuple[tuple[str, ...], str | None, bool | None]:
    """창이 보이는 면 관찰 (ADR-0028): windows(방위 목록)·windowStyle·storefront. 틀리면 제작을 멈춘다."""
    faces = item.get("windows")
    style = item.get("windowStyle")
    storefront = item.get("storefront")
    if faces is None:
        if style is not None or storefront is not None:
            raise ValueError(f"{path}: {bid} 의 windowStyle·storefront 는 windows(창이 보이는 면)와 함께 적어야 함")
        return (), None, None
    if apartment_values:
        raise ValueError(f"{path}: {bid} 는 windows(창이 보이는 면)와 corridor·rear·balconyPiers 를 함께 적을 수 없음")
    if not isinstance(faces, list) or not faces or any(f not in COMPASS8 for f in faces):
        raise ValueError(f"{path}: {bid} 의 windows {faces!r} 는 {tuple(COMPASS8)} 가운데 하나 이상의 목록이어야 함")
    if len(set(faces)) != len(faces):
        raise ValueError(f"{path}: {bid} 의 windows 에 같은 방위가 두 번 있음")
    if style is not None and style not in WINDOW_STYLES:
        raise ValueError(f"{path}: {bid} 의 windowStyle {style!r} 는 {WINDOW_STYLES} 가 아님")
    if storefront is not None and not isinstance(storefront, bool):
        raise ValueError(f"{path}: {bid} 의 storefront 는 true·false")
    return tuple(faces), style, storefront


def _voids(path, bid, items) -> tuple:
    out = []
    for poly in items:
        coords = tuple((float(x), float(y)) for x, y in poly)
        g = shapely.Polygon(coords) if len(coords) >= 3 else None
        if g is None or not g.is_valid or g.area <= 0:
            raise ValueError(f"{path}: {bid} 의 뚫린 마당이 올바른 다각형이 아님 (꼭짓점 3개 이상, 꼬임·면적 0 없음)")
        out.append(coords)
    return tuple(out)


def cut_voids(footprint, voids, origin) -> tuple[object | None, str | None]:
    """건물 도형(지역 좌표)에서 뚫린 마당(EPSG:5179)을 뺀다. (새 도형, None) 또는 (None, 빼지 못한 까닭)."""
    if origin is None:
        raise ValueError("뚫린 마당을 빼려면 지역 원점이 필요함")
    holes = shapely.union_all([affinity.translate(shapely.Polygon(v), -origin[0], -origin[1]) for v in voids])
    if not holes.within(footprint.buffer(VOID_TOL_M)):
        return None, "건물 도형 밖으로 나감"
    cut = footprint.difference(holes)
    if cut.is_empty or cut.geom_type != "Polygon":
        return None, "남는 도형이 둘 이상으로 나뉘거나 없어짐"
    if cut.area < MIN_VOID_LEFT * footprint.area:
        return None, "남는 도형이 너무 작음"
    return orient(cut, sign=1.0), None


def _rgb(path, bid, v) -> tuple[int, int, int]:
    s = str(v)
    if len(s) != 7 or s[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in s[1:]):
        raise ValueError(f"{path}: {bid} 의 색 {v!r} 는 #rrggbb 가 아님")
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def _pos(path, bid, v) -> float | None:
    if v is None:
        return None
    v = float(v)
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"{path}: {bid} 의 치수 {v!r} 는 양수가 아님")
    return v


@dataclass(frozen=True)
class Frame:
    """최소 외접 사각형: 중심 (cx, cy), 긴 축 단위 벡터 (ux, uy), 반 길이 a(긴 축), b(짧은 축)."""
    cx: float
    cy: float
    ux: float
    uy: float
    a: float
    b: float

    @staticmethod
    def of(poly) -> "Frame | None":
        r = poly.minimum_rotated_rectangle
        if r.geom_type != "Polygon":
            return None
        c = np.asarray(r.exterior.coords)[:4]
        e0, e1 = c[1] - c[0], c[2] - c[1]
        l0, l1 = float(np.hypot(*e0)), float(np.hypot(*e1))
        if min(l0, l1) < 0.5:
            return None
        e, la, lb = (e0, l0, l1) if l0 >= l1 else (e1, l1, l0)
        u = e / np.hypot(*e)
        if u[0] < -EPS or (abs(u[0]) <= EPS and u[1] < 0):  # 축 방향을 하나로 (같은 입력이면 같은 결과)
            u = -u
        m = c.mean(axis=0)
        return Frame(float(m[0]), float(m[1]), float(u[0]), float(u[1]), la / 2, lb / 2)

    @property
    def area(self) -> float:
        return 4 * self.a * self.b

    def sides(self, shape: str, ridge: str) -> list[tuple[float, float, float]]:
        """모양에 쓰는 변까지 거리 d(x, y) = k + gx·x + gy·y 의 계수 (k, gx, gy)."""
        ux, uy, vx, vy = self.ux, self.uy, -self.uy, self.ux
        s0 = self.cx * ux + self.cy * uy
        t0 = self.cx * vx + self.cy * vy
        long_sides = [(self.b + t0, -vx, -vy), (self.b - t0, vx, vy)]  # 긴 변 둘 (짧은 축 ±b)
        short_sides = [(self.a + s0, -ux, -uy), (self.a - s0, ux, uy)]  # 짧은 변 둘 (긴 축 ±a)
        if shape == "gable":
            return long_sides if ridge == "long" else short_sides
        return long_sides + short_sides

    def rect(self, grow: float = 0.01) -> list[tuple[float, float]]:
        """사각형 꼭짓점 (반시계). grow 만큼 넓혀 도형 경계가 잘리지 않게."""
        a, b = self.a + grow, self.b + grow
        ux, uy, vx, vy = self.ux, self.uy, -self.uy, self.ux
        return [(self.cx + sa * a * ux + sb * b * vx, self.cy + sa * a * uy + sb * b * vy)
                for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


@dataclass(frozen=True)
class Roof:
    """제작에 쓰는 지붕."""
    shape: str
    frame: Frame
    eave_z: float
    top_z: float
    rise: float
    horizontal: float  # 경사면 수평 폭 (마루까지면 사각형 반 폭)
    flat_z: float  # 가운데 평지붕 높이 (hip-flat-top = top_z, pitched-band = top_z − drop)
    ridge: str

    @property
    def slope(self) -> float:
        return self.rise / self.horizontal

    def _ds(self) -> list[tuple[float, float, float]]:
        return self.frame.sides(self.shape, self.ridge)

    def value(self) -> dict:
        """건물 정보 form 값 (packages/schema BuildingFormInfo)."""
        v = {"roof": self.shape, "riseM": round(self.rise, 2)}
        if self.shape in ("hip-flat-top", "pitched-band"):
            v["runM"] = round(self.horizontal, 2)
        if self.shape == "pitched-band":
            v["dropM"] = round(self.top_z - self.flat_z, 2)
        if self.shape == "gable":
            v["ridge"] = self.ridge
        return v

    def wall_top(self, xy: np.ndarray) -> np.ndarray:
        """외벽 윗선 높이 (지붕면을 따라 연속)."""
        d = np.min([k + gx * xy[:, 0] + gy * xy[:, 1] for k, gx, gy in self._ds()], axis=0)
        return self.eave_z + self.slope * np.clip(d, 0.0, self.horizontal)

    def breaks(self) -> list[tuple[float, float, float]]:
        """지붕면이 바뀔 수 있는 곳: 이 아핀 함수들의 부호가 바뀌는 점 (벽 윗선을 꺾는 곳)."""
        ds = self._ds()
        out = [(k1 - k2, gx1 - gx2, gy1 - gy2) for i, (k1, gx1, gy1) in enumerate(ds)
               for (k2, gx2, gy2) in ds[i + 1:]]
        return out + [(k - self.horizontal, gx, gy) for k, gx, gy in ds]

    def faces(self) -> list[tuple[list[tuple[float, float]], tuple[float, float, float]]]:
        """(볼록 영역, 평면 z = c + px·x + py·y). 영역은 최소 외접 사각형을 면별로 나눈 것 (마지막은 가운데 평면)."""
        ds = self._ds()
        h, s = self.horizontal, self.slope
        rect = self.frame.rect()
        out = []
        for i, (k, gx, gy) in enumerate(ds):
            region = rect
            for j, (k2, gx2, gy2) in enumerate(ds):
                if j != i:
                    region = _clip(region, (k - k2, gx - gx2, gy - gy2))  # d_i ≤ d_j
            region = _clip(region, (k - h, gx, gy))  # d_i ≤ 경사 폭
            if _area(region) > 1e-6:
                out.append((region, (self.eave_z + s * k, s * gx, s * gy)))
        center = rect
        for k, gx, gy in ds:
            center = _clip(center, (h - k, -gx, -gy))  # d ≥ 경사 폭
        if _area(center) > 1e-6:
            out.append((center, (self.flat_z, 0.0, 0.0)))
        return out


def _area(pts) -> float:
    if len(pts) < 3:
        return 0.0
    p = np.asarray(pts)
    return 0.5 * abs(float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(p[:, 1], np.roll(p[:, 0], -1))))


def _clip(pts: list[tuple[float, float]], f: tuple[float, float, float]) -> list[tuple[float, float]]:
    """볼록 다각형을 반평면 c + a·x + b·y ≤ 0 으로 자른다 (Sutherland–Hodgman)."""
    c, a, b = f
    out = []
    n = len(pts)
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        fp, fq = c + a * p[0] + b * p[1], c + a * q[0] + b * q[1]
        if fp <= EPS:
            out.append(p)
        if (fp < -EPS and fq > EPS) or (fp > EPS and fq < -EPS):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def make_roof(form: RoofForm, footprint, height: float, top_z: float) -> tuple[Roof | None, str | None]:
    """관찰값(없으면 기본값)으로 지붕을 정한다. 평지붕이면 (None, None), 경사 지붕을 만들 수 없으면 (None, 이유)."""
    if form.shape == "flat":
        return None, None
    frame = Frame.of(footprint)
    if frame is None:
        return None, "도형이 너무 좁음"
    fill = float(footprint.area) / frame.area
    if fill < MIN_FILL:
        return None, f"도형이 사각형에서 많이 벗어남 (외접 사각형의 {fill:.0%})"
    reach = frame.a if (form.shape == "gable" and form.ridge == "short") else frame.b
    horizontal = min(form.run or DEFAULT_RUN_M.get(form.shape, math.inf), reach)
    rise = form.rise or DEFAULT_RISE_M.get(form.shape) or math.tan(math.radians(DEFAULT_PITCH_DEG)) * horizontal
    rise = min(max(rise, MIN_RISE_M), MAX_RISE_RATIO * height)
    drop = min(form.drop or DEFAULT_DROP_M, 0.5 * height) if form.shape == "pitched-band" else 0.0
    return Roof(shape=form.shape, frame=frame, eave_z=top_z - rise, top_z=top_z, rise=rise, horizontal=horizontal,
                flat_z=top_z - drop, ridge=form.ridge), None


def split_ring(coords: np.ndarray, roof: Roof) -> np.ndarray:
    """닫힌 고리(처음 = 끝)의 변에 지붕면이 바뀌는 점을 넣는다 (벽 윗선이 지붕면을 정확히 따르게)."""
    out = [coords[0]]
    fs = roof.breaks()
    for p, q in zip(coords[:-1], coords[1:]):
        ts = set()
        for c, a, b in fs:
            fp, fq = c + a * p[0] + b * p[1], c + a * q[0] + b * q[1]
            if (fp < -EPS and fq > EPS) or (fp > EPS and fq < -EPS):
                t = fp / (fp - fq)
                if 1e-6 < t < 1 - 1e-6:
                    ts.add(round(t, 9))
        for t in sorted(ts):
            out.append(p + t * (q - p))
        out.append(q)
    return np.asarray(out, dtype=np.float64)


def roof_mesh(poly, roof: Roof):
    """지붕 (정점, 법선, 삼각형). 경사 띠 안쪽 벽 포함. poly 는 반시계 방향 Polygon."""
    verts, norms, tris = [], [], []
    offset = 0
    faces = roof.faces()
    for region, (c, px, py) in faces:
        piece = poly.intersection(Polygon(region))
        for g in sorted(_polygons(piece), key=lambda g: (-g.area, g.centroid.x, g.centroid.y)):
            g = orient(g, sign=1.0)
            rings = [np.asarray(g.exterior.coords)[:-1]] + [np.asarray(r.coords)[:-1] for r in g.interiors]
            v2 = np.vstack(rings)
            ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
            t = earcut.triangulate_float64(v2.astype(np.float64), ends).astype(np.int64).reshape(-1, 3)
            if not len(t):
                continue
            a, b, cc = v2[t[:, 0]], v2[t[:, 1]], v2[t[:, 2]]
            cross = (b[:, 0] - a[:, 0]) * (cc[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (cc[:, 0] - a[:, 0])
            flip = cross < 0
            t[flip] = t[flip][:, [0, 2, 1]]
            n = np.array([-px, -py, 1.0])
            verts.append(np.column_stack([v2, c + px * v2[:, 0] + py * v2[:, 1]]))
            norms.append(np.tile(n / np.linalg.norm(n), (len(v2), 1)))
            tris.append(t.reshape(-1) + offset)
            offset += len(v2)
    if roof.shape == "pitched-band" and roof.top_z - roof.flat_z > 1e-3 and faces:
        v, n, t = _band_inner_walls(poly, roof, faces[-1][0])
        if len(v):
            verts.append(v)
            norms.append(n)
            tris.append(t + offset)
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
    return np.vstack(verts), np.vstack(norms), np.concatenate(tris)


def _polygons(g) -> list:
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area > 1e-6]


def _band_inner_walls(poly, roof: Roof, center):
    """경사 띠 꼭대기에서 안쪽 평지붕으로 내려가는 벽 (평지붕 쪽을 바라봄). 외벽 위에 놓인 변은 뺀다."""
    boundary = poly.boundary
    verts, norms, tris = [], [], []
    k = 0
    for g in _polygons(poly.intersection(Polygon(center))):
        ring = np.asarray(orient(g, sign=1.0).exterior.coords)
        for p, q in zip(ring[:-1], ring[1:]):
            d = q - p
            length = float(np.hypot(*d))
            if length < 1e-6 or boundary.distance(shapely.Point(*((p + q) / 2))) < 1e-6:
                continue
            n = [-d[1] / length, d[0] / length, 0.0]  # 반시계 고리의 왼쪽 = 평지붕 쪽
            verts += [[p[0], p[1], roof.flat_z], [q[0], q[1], roof.flat_z], [q[0], q[1], roof.top_z],
                      [p[0], p[1], roof.top_z]]
            norms += [n] * 4
            tris += [k, k + 2, k + 1, k, k + 3, k + 2]  # 평지붕 쪽에서 보아 반시계
            k += 4
    return (np.asarray(verts, dtype=np.float64).reshape(-1, 3), np.asarray(norms, dtype=np.float64).reshape(-1, 3),
            np.asarray(tris, dtype=np.int64))
