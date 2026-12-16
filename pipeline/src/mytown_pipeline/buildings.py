"""건물: 외곽 돌출 메시와 건물 정보 (PR-04, FR-05, DT-02-1).

높이 근거 (앞의 것이 있으면 그것을 쓴다, ADR-0009):
- 건축물대장 표제부 높이(m). 대장 건물과 도형의 연결이 확실하면 출처 값, 면적 대조로 이었으면 추정값.
  같은 필지에서 잇지 못하면 같은 도로명주소로 잇는다(지번이 다른 건물, ADR-0030).
- 원자료(브이월드)에 높이(m)가 있으면 출처 값(source).
- 대장 지상층수 → 브이월드 지상층수 × 층고로 계산한 추정값(estimated).
- 모두 없으면 1층으로 가정한 추정값(estimated) + '층수 정보 없음' 메모.
기준면: 외곽 꼭짓점 지면 높이의 중앙값. 바닥은 최저 지면보다 0.3 m 아래까지 내려 틈을 없앤다.

지하에만 있는 시설(지하철역·지하주차장·지하상가, 대장상 지하만 있는 주차장)은 밖에서 보이지 않으므로 그리지 않고
보고서에 남긴다 (BuildingReader._underground).

창 배열 (ADR-0019): 층수 근거가 있는 건물은 용도로 양식을, 높이 ÷ 층수로 층고를, 양식(공동주택은 세대수)으로 창 간격을
정한다. 벽 정점에 칸·층 단위 좌표(_WALL)와 외관 값(_FACADE)을 넣고, 웹앱 셰이더가 창을 그린다. 모두 추정값이다.
다만 지역 보정 자료에 창 배열(복도 쪽·뒷면·세대 벽기둥)을 관찰한 건물만 창을 남긴다(keep_observed_facades, ADR-0024).
관찰하지 않은 건물은 창 없는 민 벽이고, 측벽 동 번호(_LABEL)는 쓰지 않는다.
관찰한 건물도 창은 관찰한 두 면(앞·뒤)에만 그린다. 끝 벽은 도형의 장단비와 상관없이 민 벽이다(_observed_faces, ADR-0027).
아파트가 아닌 건물(상가동·유치원·관리동 등)은 창이 보이는 면(windows, 여덟 갈래 방위)을 관찰해 그 면에만 창을 그린다
(_observed_window_faces, ADR-0028).

지붕 (ADR-0023): 기본은 평지붕. 지역 보정 자료에 관찰한 지붕 형태가 있는 건물만 경사 지붕을 만들고(roofs.py),
외벽 윗선이 지붕면을 따른다. 건물 최고점(높이)은 그대로이고 처마 아래 층에만 창을 그린다.

도면 기반 형태 (ADR-0031): 환경영향평가서 같은 공개 도면에서 모양을 읽은 건물은 외곽 돌출 대신 drawings.py 가 만든
메시 조각(Building.solid)을 그대로 쓴다. 그런 건물이 없으면 산출물은 전과 같다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

import mapbox_earcut as earcut
import numpy as np
import shapely
from shapely.geometry.polygon import orient

from .entrances import WALL_ENTRANCE, Vestibule, vestibule_walls
from .gltf import Primitive
from .register import SOURCE_ID as REGISTER_SOURCE, Match, RegisterIndex, address_key, pnu_of_building_id
from .roofs import (COMPASS, COMPASS8, SHAPES as ROOF_SHAPES, WINDOW_STYLES, Appearance, FormSet, Roof, cut_voids, make_roof,
                    roof_mesh, split_ring)
from .sources import Feature, FieldPick

# 원자료 속성 후보(소문자). 실제로 고른 필드는 보고서에 남는다.
FIELDS = {
    "id": ("bd_mgt_sn", "bdmgtsn", "bd_mgt_no", "bld_mgt_sn", "ufid", "pnu"),
    "name": ("buld_nm", "bd_nm", "bld_nm", "bul_man_no_nm"),
    "detail": ("buld_nm_dc", "bdnmdc", "dong_nm", "bld_dong_nm"),
    "floors": ("gro_flo_co", "grnd_flr", "grnd_flo_co", "ground_flo", "flr_co"),
    "height": ("height", "bld_hgt", "hgt", "buld_hg"),
    "use": ("bdtyp_cd_nm", "main_purps_cd_nm", "bd_typ_nm", "buld_se_cd_nm", "bdtyp_cd", "buld_se_cd"),
    "road": ("rn", "road_nm", "rd_nm"),
    "sigungu": ("sigungu", "sgg_nm"),
    "main_no": ("buld_mnnm", "bd_mnnm", "buld_no"),
    "sub_no": ("buld_slno", "bd_slno"),
}

# 화면 색(용도 분류). 표현일 뿐 자료 값이 아니다.
USE_COLORS = {
    "residential": (236, 230, 218),
    "commercial": (218, 224, 234),
    "public": (232, 220, 204),
    "other": (224, 224, 224),
}


# 창 배열 (ADR-0019). 정점 속성 _FACADE 의 양식 번호 = 이 순서 + 1 (0 = 창 없음). 웹앱 셰이더와 같은 순서
FACADE_STYLES = ("apartment", "house", "shop", "office", "generic")
assert FACADE_STYLES == WINDOW_STYLES  # 보정 자료 windowStyle 이 받는 값 (roofs.py, ADR-0028)
# v2: 창 배열을 관찰한 건물만 창을 남긴다 (ADR-0024). v3: 그 건물도 관찰한 두 면에만 창, 끝 벽은 민 벽 (ADR-0027)
# v4: 아파트가 아닌 건물은 창이 보이는 면(windows)을 관찰해 그 면에만 창 (ADR-0028)
FACADE_ALGORITHM = "facade-v4"
UNOBSERVED_FACADE_NOTE = "창 배열을 관찰한 지역 보정 자료가 없어 창을 그리지 않음 (ADR-0024)"
OBSERVED_FACES_NOTE = "창은 창 배열을 관찰한 두 면에만 그리고 끝 벽은 창 없는 민 벽 (ADR-0027)"
FACADE_BAY_M = {"apartment": 3.3, "house": 3.2, "shop": 3.0, "office": 1.6, "generic": 3.4}  # 목표 창 간격
FLOOR_HEIGHT_RANGE_M = (2.4, 6.0)  # 높이 ÷ 층수를 이 범위로 제한해 층고로 쓴다
APARTMENT_BAY_RANGE_M = (2.4, 4.5)  # 세대수로 계산한 공동주택 창 간격의 범위
# 최소 외접 사각형 장단비가 이 이상인 공동주택 = 긴 판상형 (짧은 옆면은 창 없는 측벽). 층수·용도로 추정할 때의 기준이고,
# 창 배열을 관찰한 건물은 장단비를 보지 않는다 (_observed_faces, ADR-0027)
SLAB_ASPECT = 2.5
SIDE_WALL_DEG = 30.0  # 짧은 축과 이 각도 안으로 나란한 변을 측벽으로 본다. 관찰 방위가 긴 축과 이 각도 안이면 짧은 변 쪽이 앞·뒤
# 창을 그리지 않는 주용도 (창이 드물거나 모양을 짐작할 근거가 없음)
NO_WINDOW_USES = ("공장", "창고", "자동차", "위험물", "동물", "식물", "자원순환", "분뇨", "발전", "묘지", "장례",
                  "교정", "국방", "군사", "방송통신")
STOREFRONT_USES = ("근린생활", "판매")  # 1층 상점 유리면
HOUSING_WORDS = ("주택", "아파트", "연립", "다세대", "다가구", "기숙사")
# 측벽 동 번호 (ADR-0019). 웹앱 셰이더와 같은 값: 글자 높이(층), 글자 폭 ÷ 높이, 위 끝에서 글자 위까지(층)
LABEL_HEIGHT_FLOORS = 1.8
LABEL_DIGIT_ASPECT = 0.6
LABEL_TOP_GAP_FLOORS = 1.0
LABEL_MIN_FLOORS = 5
LABEL_MARGIN_FLOORS = 0.4  # 측벽 폭 = 글자 폭 + 이 값(층고 단위) 이상이어야 번호를 쓴다
WALL_BLANK, WALL_WINDOWS, WALL_SIDE, WALL_CORRIDOR = 0, 1, 2, 3  # _FACADE 셋째 값 (3 = 복도식 복도 띠, ADR-0023)
assert WALL_ENTRANCE == 4  # 4 = 현관 상자 벽 (entrances.py, ADR-0023)
WALL_CORE = 5  # 계단실 기둥 (ADR-0023): 현관 위 세로 띠, 층마다 작은 계단 창
CORRIDOR_MIN_COS = 0.5  # 바깥 법선이 복도 쪽 방위와 60° 안쪽인 창 벽을 복도 벽으로 본다
# 창이 보이는 면 (ADR-0028): 바깥 법선에 가장 가까운 여덟 갈래 방위가 관찰 목록에 있는 벽만 창 벽 (22.5° 안쪽)
FACE_MIN_COS = float(np.cos(np.radians(22.5))) - 1e-9
FACE_NAMES = {"north": "북", "northeast": "북동", "east": "동", "southeast": "남동", "south": "남", "southwest": "남서",
              "west": "서", "northwest": "북서"}
REAR_STYLE = "generic"  # 계단식 뒷면(ADR-0023)의 작은 창 양식
PIER_CODE_OFFSET = 1  # _FACADE 넷째 값 = 세대당 칸 수 + 1 (2 이상이면 세대 벽기둥, 1 = 1층 상점 유리면, ADR-0023)
CORE_MIN_M = 1.0  # 계단실 기둥 띠가 벽에 걸치는 최소 길이


# 지하에만 있는 시설 (밖에서 보이지 않으므로 그리지 않는다). BuildingReader._underground 참고
UNDERGROUND_FLOORS = ("0", "0.0")
STATION_SUFFIX = "역"
UNDERGROUND_WORDS = ("지하주차장", "지하상가", "지하철")
PARKING_WORD = "주차"  # 대장 건물명·주용도·기타용도
PARKING_USES = ("자동차관련시설",)


def use_class(use: str | None) -> str:
    if not use:
        return "other"
    u = str(use)
    if any(k in u for k in ("주택", "아파트", "연립", "다세대", "기숙사")) or u.startswith(("01", "02")):
        return "residential"
    if any(k in u for k in ("근린", "판매", "업무", "숙박", "위락")) or u.startswith(("03", "04", "07", "10", "14", "15")):
        return "commercial"
    if any(k in u for k in ("교육", "의료", "공공", "문화", "종교", "노유자", "운동")):
        return "public"
    return "other"


def _has_hangul(text: str) -> bool:
    return any("가" <= ch <= "힣" for ch in text)


def facade_style(use: str | None, etc_use: str | None, floors: int) -> str | None:
    """창 배열 양식 (ADR-0019). 창을 그리지 않는 용도면 None.

    용도 이름(한글)만 본다. 브이월드 건물구분 코드('0' 지상 등)처럼 이름이 아닌 값은 용도 정보 없음으로 본다.
    etc_use(대장 기타용도, 예: '공동주택(아파트)')는 아파트 여부를 가리는 데만 쓴다.
    """
    u = str(use).strip() if use is not None else ""
    if not _has_hangul(u):
        return "generic"
    if any(k in u for k in NO_WINDOW_USES):
        return None
    if any(k in u for k in HOUSING_WORDS):
        apt = "아파트" in u or "아파트" in str(etc_use or "")
        return "apartment" if apt or floors >= 5 else "house"
    if "업무" in u:
        return "office"
    if any(k in u for k in ("근린", "판매", "숙박", "위락")):
        return "shop"
    return "generic"


def dong_number(*names) -> int:
    """건물 동 명칭의 번호 ('101동', '제101동', '1101' → 101, 101, 1101). 번호가 아니면('가동', '상가동') 0."""
    for name in names:
        m = re.fullmatch(r"제?(\d{1,4})동?", re.sub(r"\s", "", str(name or "")))
        if m and int(m.group(1)) > 0:
            return int(m.group(1))
    return 0


def _long_axis(poly) -> tuple[tuple[float, float] | None, float, float]:
    """최소 외접 사각형의 긴 축 단위 벡터, 긴 변 길이, 장단비."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return None, float(r.length), 1.0
    c = np.asarray(r.exterior.coords)
    e0, e1 = c[1] - c[0], c[2] - c[1]
    l0, l1 = float(np.hypot(*e0)), float(np.hypot(*e1))
    if min(l0, l1) < 1e-6:
        return None, max(l0, l1), 1.0
    e, length = (e0, l0) if l0 >= l1 else (e1, l1)
    return (float(e[0] / length), float(e[1] / length)), length, length / min(l0, l1)


def _unit_bays(span: float, households: int, floors: int) -> tuple[float, int, float, str]:
    """공동주택 창 간격 (ADR-0019): 창 벽 길이 span 을 층당 세대수로 나눈 세대 폭을 목표 간격에 가까운 칸으로 나눈다.

    (세대 폭 m, 세대당 칸 수, 창 간격 m, 건물 정보 note) 를 돌려준다.
    """
    per_floor = households / floors
    unit = span / per_floor
    k = max(1, int(round(unit / FACADE_BAY_M["apartment"])))
    bay = min(max(unit / k, APARTMENT_BAY_RANGE_M[0]), APARTMENT_BAY_RANGE_M[1])
    note = (f"건축물대장 세대수 {households} ÷ 지상 {floors}층 = 층당 {per_floor:.1f}세대,"
            f" 세대 폭 약 {unit:.1f} m를 {k}칸으로")
    return unit, k, bay, note


def _num(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) and v > 0 else None


@dataclass(frozen=True)
class Facade:
    """창 배열 추정값 (ADR-0019)."""
    style: str
    floors: int  # 창을 그리는 층 수
    floor_h: float  # 층고 m
    bay: float  # 목표 창 간격 m
    storefront: bool  # 1층 상점 유리면
    ground_z: float  # 0층 바닥 (건물 기준면)
    # 창을 그리는 두 면이 놓인 축. 이 축과 60° 넘게 벌어진 변은 창 없는 끝 벽(측벽)이다. 긴 판상형 공동주택은 긴 축
    # (ADR-0019), 창 배열을 관찰한 건물은 관찰한 두 면의 축 (ADR-0027). None 이면 모든 변이 창 벽
    slab_axis: tuple[float, float] | None = None
    label: int = 0  # 측벽에 쓸 동 번호 (0 = 없음)
    corridor: tuple[float, float] | None = None  # 복도식 공동주택의 복도 쪽 방위 단위 벡터 (ADR-0023)
    rear: tuple[float, float] | None = None  # 계단식 공동주택의 뒷면 방위 단위 벡터 (ADR-0023)
    unit_m: float = 0.0  # 대장 세대수로 계산한 세대 폭 (공동주택, 없으면 0)
    unit_cells: int = 0  # 세대 폭을 나눈 창 칸 수
    register_units: tuple[int, int] | None = None  # 세대 폭 계산 근거: (대장 세대수, 대장 지상층수). 공동주택만
    # 창이 보이는 면의 바깥 방위 단위 벡터들 (ADR-0028, 아파트가 아닌 건물). 있으면 이 면들에만 창을 그린다
    faces: tuple[tuple[float, float], ...] | None = None
    piers: bool = False  # 발코니 면을 세대마다 벽기둥으로 나눔 (ADR-0023)
    observed: bool = False  # 지역 보정 자료에 창 배열 관찰 기록이 있음 (ADR-0023). 없으면 창을 그리지 않는다 (ADR-0024)

    @property
    def style_id(self) -> int:
        return FACADE_STYLES.index(self.style) + 1


@dataclass
class Building:
    key: str
    footprint: object  # 지역 좌표 Polygon
    info: dict
    base_z: float
    top_z: float
    color: tuple[int, int, int]
    height_kind: str = "assumed"  # register | register-estimated | source | floors | assumed
    facade: Facade | None = None
    roof: Roof | None = None  # 경사 지붕 (ADR-0023). None 이면 top_z 의 평지붕
    appearance: Appearance | None = None  # 관찰한 복도 쪽·색 (ADR-0023). None 이면 용도별 기본색
    entrances: list[Vestibule] = field(default_factory=list)  # 관찰한 1층 현관 상자 (ADR-0023)
    signs: list = field(default_factory=list)  # 관찰한 벽 글자 사각형 (wallsigns.WallSign, ADR-0023)
    # 도면에서 읽은 입체 (drawings.py, ADR-0031): (메시 6개 값, 색) 조각들. 있으면 외곽 돌출 대신 이것을 그린다
    solid: list | None = None


class BuildingReader:
    def __init__(self, source_id: str, floor_height: float, register: RegisterIndex | None = None):
        self.source_id = source_id
        self.floor_height = floor_height
        self.register = register
        self.picks = {k: FieldPick(v) for k, v in FIELDS.items()}
        self.counts = {"total": 0, "height_register": 0, "height_source": 0, "height_from_floors": 0,
                       "height_assumed": 0, "no_id": 0, "skipped_empty": 0,
                       "skipped_underground": 0, "facade_none": 0,
                       **{f"facade_{s}": 0 for s in FACADE_STYLES}}
        self.underground: list[dict] = []  # 지하 시설로 보고 그리지 않은 도형 (보고서에 남긴다)

    def fields_used(self) -> dict:
        return {k: p.chosen for k, p in self.picks.items()}

    def _underground(self, p: dict, m: Match | None) -> dict | None:
        """지하에만 있는 시설이면 보고 항목 {name, reason}, 아니면 None.

        도로명주소 건물의 지상층수 0은 '정보 없음'으로도 쓰이므로(상가동·빌라·학교 등) 층수만으로는 빼지 않는다.
        원자료 지상층수가 없거나 0이고 높이 값이 없으며 확실히 이어진 대장도 지상층이 있다고 하지 않는 도형 가운데 다음만
        뺀다 (면적 대조로 이은 대장은 같은 필지의 다른 건물일 수 있어 따지지 않는다 — 예: 대원지하주차장이 5층 건물과 이어짐).
        1. 원자료 지상층수가 0이고 이름이 지하 시설을 가리킴: '…역'(성남의 지하철역은 모두 지하 역사),
           이름에 지하주차장·지하상가·지하철이 든 것.
        2. 확실히 이어진(동 명칭·필지 1:1) 대장이 지상 0층·지하 1층 이상이고 용도가 주차장(자동차관련시설)인 것.
           대장의 지상 0층은 입력 오류로 보이는 경우(비탈의 다세대주택 등)가 있어 용도가 주차장인 것만 믿는다.
        """
        raw_floors = self.picks["floors"].get(p)
        if _num(raw_floors) is not None or _num(self.picks["height"].get(p)) is not None:
            return None
        rec = m.record if m is not None else None
        if rec is not None and rec.floors > 0 and m.exact:
            return None  # 면적 대조로만 이은(추정) 대장의 지상층은 이름 근거를 뒤집지 않는다
        name = str(self.picks["name"].get(p) or "")
        full = " ".join(x for x in (name, str(self.picks["detail"].get(p) or "")) if x)
        if str(raw_floors).strip() in UNDERGROUND_FLOORS and (
                name.endswith(STATION_SUFFIX) or any(w in full for w in UNDERGROUND_WORDS)):
            return {"name": full, "reason": "이름이 지하 시설"}
        if rec is not None and m.exact and rec.underground_floors > 0 and (
                rec.use in PARKING_USES or any(PARKING_WORD in s for s in (rec.name, rec.use, rec.etc_use))):
            return {"name": full or rec.name or None,
                    "reason": f"건축물대장 지상 0층·지하 {rec.underground_floors}층, {rec.etc_use or rec.use} ({m.describe()})"}
        return None

    def read(self, features: list[Feature], to_local, sample_local) -> list[Building]:
        out: list[Building] = []
        seen: dict[str, int] = {}
        matches: dict[str, Match] = {}
        if self.register:
            items = []
            for idx, f in enumerate(features):
                raw_id = self.picks["id"].get(f.props)
                if raw_id is None or f.geom.is_empty:
                    continue
                pnu = pnu_of_building_id(raw_id)
                addr = address_key(pnu[:5], self.picks["road"].get(f.props), self.picks["main_no"].get(f.props),
                                   self.picks["sub_no"].get(f.props)) if pnu else None
                items.append((f"{idx:08d}", pnu, self.picks["detail"].get(f.props) or "",
                              float(f.geom.area), self.picks["name"].get(f.props) or "", addr))
            matches = self.register.match(items)
        for idx, f in enumerate(features):
            polys = [g for g in getattr(f.geom, "geoms", [f.geom]) if g.geom_type == "Polygon" and g.area > 1.0]
            if not polys:
                self.counts["skipped_empty"] += 1
                continue
            p = f.props
            why = self._underground(p, matches.get(f"{idx:08d}"))
            if why:
                self.counts["skipped_underground"] += 1
                self.underground.append({"id": str(self.picks["id"].get(p) or f"noid-{idx}"), **why})
                continue
            raw_id = self.picks["id"].get(p)
            if raw_id is None:
                self.counts["no_id"] += 1
                raw_id = f"noid-{idx}"
            for part, poly in enumerate(sorted(polys, key=lambda g: -g.area)):
                key = str(raw_id) if part == 0 else f"{raw_id}#{part}"
                if key in seen:
                    seen[key] += 1
                    key = f"{key}~{seen[key]}"
                else:
                    seen[key] = 0
                out.append(self._one(key, orient(to_local(poly), sign=1.0), p, sample_local,
                                     matches.get(f"{idx:08d}")))
        self.counts["total"] = len(out)
        return out

    def _one(self, key, footprint, p, sample_local, match: Match | None = None) -> Building:
        ring = np.asarray(footprint.exterior.coords)[:-1]
        ground = sample_local(ring[:, 0], ring[:, 1])
        g_med = float(np.median(ground))
        g_min = float(np.min(ground))

        rec = match.record if match is not None else None
        linked = match.describe() if match is not None else ""

        def from_register(value, what: str = ""):
            note = linked + (f", {what}" if what else "")
            if match.exact:
                return {"value": value, "basis": "source", "source": REGISTER_SOURCE, "note": note}
            return {"value": value, "basis": "estimated", "source": REGISTER_SOURCE, "note": note}

        src_height = _num(self.picks["height"].get(p))
        vw_floors = _num(self.picks["floors"].get(p))
        reg_floors = float(rec.floors) if rec is not None and rec.floors > 0 else None
        floors = reg_floors if reg_floors is not None else vw_floors
        floors_val = None
        if reg_floors is not None:
            floors_val = from_register(int(reg_floors))
        kind = "assumed"
        if rec is not None and rec.height_ok():
            height = rec.height
            h_val = from_register(round(height, 2), "기준면: 외곽 지면 높이 중앙값")
            kind = "register" if match.exact else "register-estimated"
            self.counts["height_register"] += 1
        elif src_height is not None:
            height = src_height
            h_val = {"value": round(height, 2), "basis": "source", "source": self.source_id}
            kind = "source"
            self.counts["height_source"] += 1
        elif floors is not None:
            height = floors * self.floor_height
            whose = "대장 지상층수" if reg_floors is not None else "지상층수"
            h_val = {"value": round(height, 2), "basis": "estimated",
                     "note": f"{whose} {int(floors)} × {self.floor_height:g} m, 기준면: 외곽 지면 높이 중앙값"}
            if reg_floors is not None:
                h_val["source"] = REGISTER_SOURCE
                h_val["note"] += f" ({linked})"
            kind = "floors"
            self.counts["height_from_floors"] += 1
        else:
            height = self.floor_height
            h_val = {"value": round(height, 2), "basis": "estimated",
                     "note": "층수 정보 없음, 1층으로 가정"}
            self.counts["height_assumed"] += 1

        name = self.picks["name"].get(p)
        detail = self.picks["detail"].get(p)
        full_name = " ".join(str(x) for x in (name, detail) if x) or None
        use = self.picks["use"].get(p)
        use_val = None
        if rec is not None and rec.use:
            use = rec.use
            use_val = from_register(rec.use)
        road = self.picks["road"].get(p)
        main_no = self.picks["main_no"].get(p)
        sub_no = self.picks["sub_no"].get(p)
        address = None
        if road and _num(main_no):
            sigungu = self.picks["sigungu"].get(p)
            address = " ".join(x for x in (sigungu, str(road)) if x) + f" {int(float(main_no))}"
            if _num(sub_no):
                address += f"-{int(float(sub_no))}"

        def valued(v):
            return {"value": v, "basis": "source", "source": self.source_id} if v is not None else {
                "value": None, "basis": "missing"}

        info = {
            "id": key,
            "name": valued(full_name),
            "use": use_val or valued(str(use) if use is not None else None),
            "floors": floors_val or valued(int(floors) if floors is not None else None),
            "heightM": h_val,
            "tenants": {"value": None, "basis": "missing"},
            "address": valued(address),
            "entrances": {"value": None, "basis": "missing", "note": "출입구 자료 미연결 (IN-09, 다음 단계)"},
        }
        label = dong_number(detail, rec.dong_name if rec is not None else None)
        facade, info["facade"] = self._facade(footprint, use, rec, floors, height, kind, g_med, label)
        cls = use_class(use)
        if cls == "other" and use is None and floors is not None:
            # 용도 자료가 없으면 화면 색만 층수로 구분한다 (자료 값으로 표시하지 않음)
            cls = "residential" if floors >= 5 else "other"
        return Building(
            key=key,
            footprint=footprint,
            info=info,
            base_z=g_min - 0.3,
            top_z=g_med + height,
            color=USE_COLORS[cls],
            height_kind=kind,
            facade=facade,
        )

    def _facade(self, footprint, use, rec, floors, height: float, kind: str, ground_z: float, label: int = 0):
        """창 배열 (ADR-0019) → (Facade 또는 None, 건물 정보 facade 값). 층수 근거가 없으면 그리지 않는다."""
        if kind == "assumed":
            self.counts["facade_none"] += 1
            return None, {"value": None, "basis": "missing", "note": "층수 정보 없음"}
        n = int(floors) if floors is not None else max(1, int(round(height / self.floor_height)))
        style = facade_style(use, rec.etc_use if rec is not None else None, n)
        if style is None:
            self.counts["facade_none"] += 1
            return None, {"value": None, "basis": "missing", "note": f"창을 그리지 않는 용도 ({use})"}
        floor_h = min(max(height / n, FLOOR_HEIGHT_RANGE_M[0]), FLOOR_HEIGHT_RANGE_M[1])
        drawn = max(1, min(n, int(height / floor_h + 1e-6), 255))
        axis, long_side, aspect = _long_axis(footprint)
        bay = FACADE_BAY_M[style]
        note = None
        units = None
        if style == "apartment" and rec is not None and rec.households > 0 and rec.floors > 0:
            units = (int(rec.households), int(rec.floors))
            span = long_side if aspect >= SLAB_ASPECT else footprint.exterior.length / 2
            unit, k, bay, note = _unit_bays(span, *units)
        storefront = style == "shop" and any(k in str(use) for k in STOREFRONT_USES)
        slab = axis if style == "apartment" and aspect >= SLAB_ASPECT else None
        label = label if slab is not None and drawn >= LABEL_MIN_FLOORS else 0
        unit_m, unit_cells = (round(unit, 3), k) if note else (0.0, 0)
        fac = Facade(style=style, floors=drawn, floor_h=round(floor_h, 3), bay=round(bay, 3),
                     storefront=storefront, ground_z=ground_z, slab_axis=slab, label=label,
                     unit_m=unit_m, unit_cells=unit_cells, register_units=units)
        self.counts["facade_" + style] += 1
        val = {"value": {"style": style, "floors": drawn, "floorHeightM": round(floor_h, 2), "bayM": round(bay, 2),
                         "storefront": storefront}, "basis": "estimated"}
        if label:
            val["value"]["sideLabel"] = label
        if note:
            val["note"] = note
        return fac, val


def _ring_walls(coords: np.ndarray, z0: float, z1, facade: Facade | None = None, cores=()):
    """외곽 고리의 벽. 정점 4개씩(아래 시작, 아래 끝, 위 끝, 위 시작). 창 속성 (_WALL, _FACADE)도 함께.

    z1 은 윗선 높이 — 한 값이거나 고리 꼭짓점마다의 값(경사 지붕을 따르는 벽, ADR-0023).
    cores 는 계단실 기둥 자리 선분들(ADR-0023) — 고리는 이미 그 끝점에서 나뉘어 있어야 한다.
    """
    p0 = coords[:-1]
    p1 = coords[1:]
    d = p1 - p0
    length = np.hypot(d[:, 0], d[:, 1])
    keep = length > 1e-6
    top = np.broadcast_to(np.asarray(z1, dtype=np.float64), (len(coords),))
    z1s, z1e = top[:-1][keep], top[1:][keep]
    p0, p1, d, length = p0[keep], p1[keep], d[keep], length[keep]
    core = None
    if cores:
        mids = shapely.points((p0 + p1) / 2)
        core = np.zeros(len(p0), dtype=bool)
        for seg in cores:
            core |= shapely.distance(mids, seg) < 1e-3
    wall, code, label = _wall_attributes(d, length, z0, z1s, z1e, facade, core)
    n = np.column_stack([d[:, 1] / length, -d[:, 0] / length, np.zeros(len(length))])
    m = len(p0)
    verts = np.empty((m * 4, 3))
    verts[0::4] = np.column_stack([p0, np.full(m, z0)])
    verts[1::4] = np.column_stack([p1, np.full(m, z0)])
    verts[2::4] = np.column_stack([p1, z1e])
    verts[3::4] = np.column_stack([p0, z1s])
    normals = np.repeat(n, 4, axis=0)
    base = np.arange(m) * 4
    tris = np.column_stack([base, base + 1, base + 2, base, base + 2, base + 3]).reshape(-1)
    return verts, normals, tris, wall, code, label


def _wall_attributes(d: np.ndarray, length: np.ndarray, z0: float, z1s: np.ndarray, z1e: np.ndarray,
                     facade: Facade | None, core: np.ndarray | None = None):
    """벽 정점의 칸·층 좌표(_WALL), 외관 값(_FACADE: 양식, 층 수, 벽 종류, 1층 상점 유리면), 동 번호(_LABEL) (ADR-0019).

    - 창 벽: 변마다 round(길이 ÷ 목표 간격)칸으로 똑같이 나눠 가로 좌표가 0 → 칸 수. 칸이 하나도 안 되는 짧은 변은 민 벽.
    - 측벽(긴 판상형 공동주택의 짧은 옆면, 창 배열을 관찰한 건물의 끝 벽 — facade.slab_axis 와 60° 넘게 벌어진 변):
      창 없음. 동 번호가 들어갈 폭이면 가로 좌표를 변 가운데 0, 층고 단위로 두고 번호를 쓴다(바깥에서 보아 오른쪽이 +).
      복도 띠·뒷면 작은 창·세대 벽기둥은 창 벽에만 적용하므로 끝 벽에는 붙지 않는다.
    - 창이 보이는 면(ADR-0028): facade.faces 가 있으면 바깥 법선에 가장 가까운 여덟 갈래 방위가 그 목록에 있는 벽만
      창 벽이고 나머지는 민 벽.
    - 복도 벽(ADR-0023): 복도식 공동주택에서 바깥 법선이 복도 쪽 방위를 향한 창 벽. 칸 좌표는 창 벽과 같고 셰이더가
      층마다 난간 띠와 그늘진 복도를 그린다.
    - 계단식 뒷면(ADR-0023): 바깥 법선이 뒷면 방위를 향한 창 벽은 작은 창 양식(REAR_STYLE)으로.
    - 세대 벽기둥(ADR-0023): 발코니 면(뒷면이 아닌 창 벽)을 세대 폭으로 나눠 세대마다 같은 칸 수를 두고, 넷째 값에
      세대당 칸 수 + 1 을 넣어 셰이더가 세대 경계에 벽기둥을 그린다.
    - 계단실 기둥(ADR-0023): core 가 참인 변. 가로 좌표는 변 가운데 0 기준 m, 층마다 작은 계단 창.
    - 세로 좌표는 건물 기준면에서 층 단위. 윗선(z1s 변 시작, z1e 변 끝)은 경사 지붕이면 꼭짓점마다 다르다.
    """
    m = len(length)
    wall = np.zeros((m * 4, 2), dtype=np.float32)
    code = np.zeros((m * 4, 4), dtype=np.uint8)
    label = np.zeros(m * 4, dtype=np.uint16)
    if facade is None or m == 0:
        return wall, code, label
    bays = np.rint(length / facade.bay)
    kind = np.where(bays >= 1, WALL_WINDOWS, WALL_BLANK)
    u0, u1 = np.zeros(m), np.where(bays >= 1, bays, 0.0)
    if facade.slab_axis is not None:
        along = np.abs(d @ np.asarray(facade.slab_axis)) / length  # 긴 축과 이루는 각의 cos
        side = along < np.cos(np.radians(90.0 - SIDE_WALL_DEG))
        kind[side] = WALL_BLANK
        if facade.label:
            digits = len(str(facade.label))
            need = digits * LABEL_HEIGHT_FLOORS * LABEL_DIGIT_ASPECT + LABEL_MARGIN_FLOORS  # 글자 폭 + 양옆 여백
            half = length / (2 * facade.floor_h)
            labelled = side & (2 * half >= need)
            kind[labelled] = WALL_SIDE
            u0, u1 = np.where(labelled, -half, u0), np.where(labelled, half, u1)
            label[np.repeat(labelled, 4)] = facade.label
    outward = np.column_stack([d[:, 1], -d[:, 0]]) / length[:, None]  # 반시계 고리의 바깥 법선
    if facade.faces is not None:  # 창이 보이는 면만 창 벽 (ADR-0028)
        kind[(outward @ np.asarray(facade.faces).T).max(axis=1) < FACE_MIN_COS] = WALL_BLANK
    if facade.corridor is not None:
        kind[(kind == WALL_WINDOWS) & (outward @ np.asarray(facade.corridor) > CORRIDOR_MIN_COS)] = WALL_CORRIDOR
    style = np.full(m, facade.style_id)
    extra = np.full(m, int(facade.storefront))
    rear = np.zeros(m, dtype=bool)
    if facade.rear is not None:
        rear = (kind == WALL_WINDOWS) & (outward @ np.asarray(facade.rear) > CORRIDOR_MIN_COS)
        style[rear] = FACADE_STYLES.index(REAR_STYLE) + 1
    if facade.piers and facade.unit_m > 0 and facade.unit_cells >= 1:
        units = np.rint(length / facade.unit_m)
        balcony = (kind == WALL_WINDOWS) & ~rear & (units >= 1)
        u1 = np.where(balcony, units * facade.unit_cells, u1)
        extra[balcony] = facade.unit_cells + PIER_CODE_OFFSET
    if core is not None and core.any():
        kind[core] = WALL_CORE
        u0, u1 = np.where(core, -length / 2, u0), np.where(core, length / 2, u1)
        extra[core] = 0
        style[core] = facade.style_id
        label[np.repeat(core, 4)] = 0
    u0 = np.where(kind == WALL_BLANK, 0.0, u0)
    u1 = np.where(kind == WALL_BLANK, 0.0, u1)
    v0 = (z0 - facade.ground_z) / facade.floor_h
    wall[0::4] = np.column_stack([u0, np.full(m, v0)])
    wall[1::4] = np.column_stack([u1, np.full(m, v0)])
    wall[2::4] = np.column_stack([u1, (z1e - facade.ground_z) / facade.floor_h])
    wall[3::4] = np.column_stack([u0, (z1s - facade.ground_z) / facade.floor_h])
    code[:, 0] = np.repeat(style, 4)
    code[:, 1] = facade.floors
    code[:, 2] = np.repeat(kind, 4)
    code[:, 3] = np.repeat(extra, 4)
    return wall, code, label


def _roof(poly, z: float):
    rings = [np.asarray(poly.exterior.coords)[:-1]] + [np.asarray(r.coords)[:-1] for r in poly.interiors]
    verts2 = np.vstack(rings)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    tris = earcut.triangulate_float64(verts2.astype(np.float64), ends).astype(np.int64).reshape(-1, 3)
    if len(tris):
        a, b, c = verts2[tris[:, 0]], verts2[tris[:, 1]], verts2[tris[:, 2]]
        cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        flip = cross < 0
        tris[flip] = tris[flip][:, [0, 2, 1]]
    verts = np.column_stack([verts2, np.full(len(verts2), z)])
    normals = np.tile([0.0, 0.0, 1.0], (len(verts2), 1))
    return verts, normals, tris.reshape(-1)


def _wall_ring(coords: np.ndarray, b: Building, cores=()):
    """벽 고리와 바닥·윗선 높이. 계단실 기둥 끝점(ADR-0023)에서 나누고, 경사 지붕이면 지붕면이 바뀌는 곳에 꼭짓점을
    넣고 윗선이 지붕을 따른다."""
    if cores:
        coords = _cut_ring(coords, cores)
    if b.roof is None:
        return coords, b.base_z, b.top_z
    ring = split_ring(coords, b.roof)
    return ring, b.base_z, b.roof.wall_top(ring)


def _cut_ring(coords: np.ndarray, cores) -> np.ndarray:
    """고리 변 위에 놓인 선분 끝점을 꼭짓점으로 넣는다."""
    out = []
    for a, c in zip(coords[:-1], coords[1:]):
        out.append(a)
        e = c - a
        length = float(np.hypot(*e))
        if length < 1e-9:
            continue
        t = e / length
        cuts = []
        for seg in cores:
            for q in np.asarray(seg.coords):
                s = float((q - a) @ t)
                off = abs(float((q - a) @ np.array([t[1], -t[0]])))
                if off < 1e-6 and 1e-6 < s < length - 1e-6:
                    cuts.append(s)
        for s in sorted(set(round(s, 9) for s in cuts)):
            out.append(a + t * s)
    out.append(coords[-1])
    return np.asarray(out)


def core_segments(poly, entrances, through: bool) -> list:
    """현관 상자 위 계단실 기둥 자리 (ADR-0023): 상자가 붙은 벽 위, 상자 폭만큼. through(복도식)이면 현관에서 건물을
    지나 처음 만나는 반대쪽 벽에도. 벽에 CORE_MIN_M 보다 짧게 걸치면 넣지 않는다."""
    ring = np.asarray(orient(poly, sign=1.0).exterior.coords)
    segs = []
    for v in entrances:
        pts = np.asarray(v.polygon.exterior.coords)
        e = pts[v.door_edge + 1] - pts[v.door_edge]
        width = float(np.hypot(*e))
        n = np.array([e[1], -e[0]]) / width
        door = np.asarray(v.door[:2])
        opposite = None
        for a, c in zip(ring[:-1], ring[1:]):
            ed = c - a
            length = float(np.hypot(*ed))
            if length < 1e-9:
                continue
            t = ed / length
            m = np.array([t[1], -t[0]])
            s = float((door - a) @ t)
            lo, hi = max(0.0, s - width / 2), min(length, s + width / 2)
            if hi - lo < CORE_MIN_M:
                continue
            seg = shapely.LineString([a + t * lo, a + t * hi])
            if m @ n > 0.9 and shapely.LineString([a, c]).distance(v.polygon) < 0.3:
                segs.append(seg)
            elif through and m @ n < -0.9:
                behind = -float((door - a) @ m)
                if behind > 0 and (opposite is None or behind < opposite[0]):
                    opposite = (behind, seg)
        if opposite is not None:
            segs.append(opposite[1])
    return segs


def apply_forms(buildings: list[Building], forms: FormSet | None, origin: tuple[float, float] | None = None) -> dict:
    """지역 보정 자료의 지붕 형태를 건물에 적용한다 (ADR-0023). 보고서 항목을 돌려준다.

    뚫린 마당(voids)이 있으면 먼저 건물 도형에서 뺀다(origin: 지역 원점, EPSG:5179). 빼지 못하면 보고서에 남긴다.

    창 배열(복도 쪽·뒷면·세대 벽기둥)을 관찰한 건물은 관찰한 두 면에만 창을 남기고 끝 벽은 민 벽으로 둔다(ADR-0027).
    아파트가 아닌 건물은 창이 보이는 면(windows)에만 창을 둔다(ADR-0028). 창 추정값이 없어 그리지 못한 건물은 보고서
    appearance.facesWithoutFacade 에 남긴다.

    건물 정보에 form(추정값, 출처·관찰일)을 넣고, 경사 지붕이면 처마 높이로 층고를 다시 계산해 처마 아래 층에만 창을
    그린다. 이 동의 건물에서 찾지 못한 ID, 경사 지붕을 만들지 못한 건물(평지붕으로 둠)은 보고서에 남긴다.
    """
    if forms is None:
        return {"available": False}
    by_key = {b.key: b for b in buildings}
    applied = {s: 0 for s in ROOF_SHAPES}
    looks = {"windows": 0, "corridor": 0, "colors": 0, "rear": 0, "piers": 0, "piersWithoutUnit": [],
             "faces": 0, "facesWithoutFacade": []}
    flat_fallback, not_found = [], []
    voids = {"applied": 0, "areaM2": 0.0, "skipped": []}
    for bid in sorted(forms.forms):
        form = forms.forms[bid]
        b = by_key.get(bid)
        if b is None:
            not_found.append(bid)
            continue
        height = float(b.info["heightM"]["value"])
        note = f"관찰 {forms.observed_at}"
        if form.voids:
            cut, void_why = cut_voids(b.footprint, form.voids, origin)
            if void_why:
                voids["skipped"].append({"id": bid, "reason": void_why})
                note += f", 뚫린 마당은 {void_why} — 빼지 않음"
            else:
                removed = b.footprint.area - cut.area
                b.footprint = cut
                voids["applied"] += 1
                voids["areaM2"] = round(voids["areaM2"] + removed, 1)
                note += f", 뚫린 마당 {len(form.voids)}곳({removed:.0f} m²)을 도형에서 뺌"
        seen = form.appearance
        if seen is not None and (seen.corridor or seen.rear or seen.piers) and b.facade is not None:
            # 창 배열을 관찰한 건물만 창을 남기고 (ADR-0024), 그 창도 관찰한 두 면에만 둔다 (ADR-0027).
            # 처마 높이로 층고를 고치기(_facade_under_eave) 전에 한다 — 건물 정보 note 를 세대 폭부터 다시 쓰므로
            b.facade, b.info["facade"] = _observed_faces(b.facade, b.info["facade"], b.footprint,
                                                         seen.corridor or seen.rear)
        elif seen is not None and seen.faces:
            # 아파트가 아닌 건물: 창이 보이는 면에만 창 (ADR-0028). 층수 근거가 없거나 창을 그리지 않는 용도면 그릴 창이 없다
            if b.facade is None:
                looks["facesWithoutFacade"].append(bid)
            else:
                b.facade, b.info["facade"] = _observed_window_faces(b.facade, b.info["facade"], seen)
                looks["faces"] += 1
        roof, why = make_roof(form, b.footprint, height, b.top_z)
        if why:
            flat_fallback.append({"id": bid, "observed": form.shape, "reason": why})
            note += f", {form.shape} 로 보았으나 {why} — 평지붕으로 그림"
            value = {"roof": "flat", "riseM": 0.0}
        elif roof is None:
            value = {"roof": "flat", "riseM": 0.0}
        else:
            value = roof.value()
            measured = [k for k, v in (("rise", form.rise), ("run", form.run), ("drop", form.drop)) if v is not None]
            note += (f", 잰 값 {'·'.join(measured)}" if measured else ", 치수는 기본값") + \
                ", 최고점 = 건물 높이, 최소 외접 사각형 기준"
            b.roof = roof
            if b.facade is not None:
                b.facade, b.info["facade"] = _facade_under_eave(b.facade, b.info["facade"], b.info, height - roof.rise)
        applied[value["roof"]] += 1
        app = form.appearance
        if app is not None:
            b.appearance = app
            value = {**value, **app.value()}
            looks["colors"] += int("colors" in value)
            note += ", 외관(" + "·".join(k for k, on in (("복도 쪽", app.corridor), ("색", "colors" in value),
                                                       ("뒷면", app.rear), ("벽기둥", app.piers),
                                                       ("창 면", app.faces)) if on) + ") 관찰 (ADR-0023)"
            if (app.corridor or app.rear or app.piers or app.faces) and b.facade is not None:
                looks["windows"] += 1  # 창을 관찰한 건물 (_observed_faces·_observed_window_faces 가 observed 로 표시함)
            if (app.rear or app.piers) and b.facade is not None:
                fac = b.facade
                extra = []
                if app.rear:
                    fac = replace(fac, rear=COMPASS[app.rear])
                    looks["rear"] += 1
                    extra.append(f"계단식: {app.rear} 쪽 뒷면은 작은 창으로")
                if app.piers and fac.unit_m > 0:
                    fac = replace(fac, piers=True)
                    looks["piers"] += 1
                    extra.append(f"발코니 면은 세대 폭 {fac.unit_m:g} m 마다 벽기둥")
                elif app.piers:
                    looks["piersWithoutUnit"].append(bid)
                b.facade = fac
                fv = b.info["facade"]
                if extra:
                    msg = ", ".join(extra) + " (ADR-0023)"
                    b.info["facade"] = {**fv, "note": f"{fv['note']}; {msg}" if fv.get("note") else msg}
            if app.corridor and b.facade is not None:
                looks["corridor"] += 1
                b.facade = replace(b.facade, corridor=COMPASS[app.corridor])
                fv = b.info["facade"]
                extra = f"복도식: {app.corridor} 쪽 긴 벽은 층마다 복도 띠로 그림 (ADR-0023)"
                b.info["facade"] = {**fv, "note": f"{fv['note']}; {extra}" if fv.get("note") else extra}
        b.info["form"] = {"value": value, "basis": "estimated", "source": forms.source, "note": note}
    return {"available": True, **forms.report(), "applied": {k: v for k, v in applied.items() if v},
            "appearance": looks, **({"voids": voids} if voids["applied"] or voids["skipped"] else {}),
            "flatFallback": flat_fallback, "notInRegion": not_found}


def _observed_faces(fac: Facade, val: dict, footprint, toward: str | None) -> tuple[Facade, dict]:
    """창 배열을 관찰한 건물의 창 벽 (ADR-0027): 관찰한 두 면(앞·뒤)에만 창을 그리고 끝 벽은 민 벽이다.

    두 면이 놓인 축은 도형의 최소 외접 사각형으로 정한다. 관찰한 방위 toward(복도 쪽·뒷면, COMPASS 키)가 긴 축과
    SIDE_WALL_DEG 안쪽이면 그 방위를 보는 짧은 변 쪽 두 면이고, 그 밖(방위가 없을 때 포함)에는 긴 변 쪽 두 면이다.
    장단비는 보지 않는다. 세대 폭은 그 두 면의 길이(사각형의 그 변) ÷ 층당 세대수로 다시 계산한다(끝 벽 길이 빼고).
    긴 판상형이라 이미 같은 축으로 그리던 건물은 값을 바꾸지 않는다. 돌려주는 Facade 는 관찰한 건물이다(ADR-0024).
    """
    axis, long_side, aspect = _long_axis(footprint)
    if axis is None:  # 외접 사각형이 납작해 축을 정할 수 없음 — 창 벽은 그대로
        return replace(fac, observed=True), val
    span = long_side
    if toward is not None and abs(float(np.dot(COMPASS[toward], axis))) >= np.cos(np.radians(SIDE_WALL_DEG)):
        axis, span = (-axis[1], axis[0]), long_side / aspect  # 그 방위를 보는 짧은 변 쪽이 앞·뒤
    if fac.slab_axis is not None and abs(float(np.dot(axis, fac.slab_axis))) > 1.0 - 1e-9:
        return replace(fac, observed=True), val  # 긴 판상형: 이미 같은 축의 두 면에만 창 (ADR-0019)
    fac = replace(fac, slab_axis=(float(axis[0]), float(axis[1])), observed=True)
    value = dict(val.get("value") or {})
    note = val.get("note")
    if fac.register_units is not None:
        unit, k, bay, note = _unit_bays(span, *fac.register_units)  # 둘레로 계산한 세대 폭 note 를 바꾼다
        fac = replace(fac, bay=round(bay, 3), unit_m=round(unit, 3), unit_cells=k)
        value["bayM"] = round(bay, 2)
    return fac, {**val, "value": value, "note": f"{note}; {OBSERVED_FACES_NOTE}" if note else OBSERVED_FACES_NOTE}


def _observed_window_faces(fac: Facade, val: dict, app: Appearance) -> tuple[Facade, dict]:
    """아파트가 아닌 건물의 창 (ADR-0028): 창이 보이는 면(app.faces, 여덟 갈래 방위)에만 창을 그린다.

    벽마다 바깥 법선에 가장 가까운 여덟 갈래 방위가 목록에 있는 벽만 창 벽이다(_wall_attributes, FACE_MIN_COS).
    판상형 측벽 판정(ADR-0019 4장, ADR-0027)은 쓰지 않는다. 관찰한 양식(app.style)이 있으면 그 양식과 목표 창 간격으로,
    1층 상점 유리면(app.storefront)이 있으면 그 값으로 바꾸고, 없으면 주용도로 고른 값 그대로다. 층수·층고는 그대로.
    돌려주는 Facade 는 관찰한 건물이다(ADR-0024). 건물 정보 facade 는 추정값이고 note 에 창 면·바꾼 양식을 적는다.
    """
    style = app.style or fac.style
    restyled = style != fac.style
    # 주용도 기준 상점 유리면 = 양식이 shop 이고 주용도가 근린·판매 (BuildingReader._facade). 양식만 바꾸면 주용도로 다시 따진다
    storefront = app.storefront if app.storefront is not None else (fac.storefront and style == "shop")
    new = replace(fac, style=style, storefront=storefront, faces=tuple(COMPASS8[f] for f in app.faces),
                  slab_axis=None, label=0, observed=True)
    value = {k: v for k, v in (val.get("value") or {}).items() if k != "sideLabel"}
    value.update(style=style, storefront=storefront)
    note = val.get("note")
    if restyled:  # 창 간격은 그 양식의 목표 간격 (ADR-0019 2장). 주용도 양식의 세대 폭 근거는 쓰지 않는다
        new = replace(new, bay=FACADE_BAY_M[style], unit_m=0.0, unit_cells=0, register_units=None)
        value["bayM"] = round(FACADE_BAY_M[style], 2)
        note = None
    parts = ["창은 창이 보이는 면(" + "·".join(name for k, name in FACE_NAMES.items() if k in app.faces) + ")에만 그림"]
    if restyled:
        parts.append(f"양식은 보이는 모습에 가까운 {style} (주용도 기준 {fac.style})")
    if app.storefront is not None:
        parts.append("1층 상점 유리면 " + ("있음" if storefront else "없음") + " 관찰")
    msg = ", ".join(parts) + " (ADR-0028)"
    return new, {**val, "value": value, "basis": "estimated", "note": f"{note}; {msg}" if note else msg}


def keep_observed_facades(buildings: list[Building]) -> int:
    """창은 지역 보정 자료에 창 배열 관찰 기록이 있는 건물에만 남긴다 (ADR-0024). 남긴 건물 수를 돌려준다.

    관찰 기록(복도 쪽·뒷면·세대 벽기둥, ADR-0023, 창이 보이는 면, ADR-0028)이 없는 건물은 층수·용도로 추정한 창을 그리지 않는다. 건물 정보
    facade 는 '정보 없음'이 되고, 타일에 창 벽 값이 들어가지 않는다. 남긴 건물도 측벽 동 번호는 쓰지 않는다.
    보정을 모두 적용한 뒤(apply_forms·apply_entrances·apply_signs) 부른다.
    """
    kept = 0
    for b in buildings:
        if b.facade is None:
            continue
        if not b.facade.observed:
            b.facade = None
            b.info["facade"] = {"value": None, "basis": "missing", "note": UNOBSERVED_FACADE_NOTE}
            continue
        kept += 1
        if b.facade.label:
            b.facade = replace(b.facade, label=0)
            fv = b.info["facade"]
            b.info["facade"] = {**fv, "value": {k: v for k, v in fv["value"].items() if k != "sideLabel"}}
    return kept


def _facade_under_eave(fac: Facade, val: dict, info: dict, eave_h: float) -> tuple[Facade, dict]:
    """경사 지붕 건물의 창: 층고 = 처마 높이 ÷ 층수 (건물 높이에 지붕 높이가 들어 있으므로)."""
    floors = info["floors"]["value"]
    n = int(floors) if isinstance(floors, (int, float)) and floors > 0 else fac.floors
    floor_h = min(max(eave_h / n, FLOOR_HEIGHT_RANGE_M[0]), FLOOR_HEIGHT_RANGE_M[1])
    drawn = max(1, min(n, int(eave_h / floor_h + 1e-6), 255))
    new_val = {**val, "value": {**val["value"], "floors": drawn, "floorHeightM": round(floor_h, 2)}}
    extra = "층고는 처마 높이 기준 (ADR-0023)"
    new_val["note"] = f"{val['note']}; {extra}" if val.get("note") else extra
    return replace(fac, floors=drawn, floor_h=round(floor_h, 3)), new_val


def buildings_primitive(buildings: list[Building], material: int, simplify: float = 0.0,
                        facade: bool = True) -> Primitive | None:
    """건물 메시. facade 이면 창 속성 _WALL·_FACADE 를 넣는다 (ADR-0019, 창이 보이지 않는 원경은 False)."""
    facade = facade and any(b.facade is not None or b.entrances or b.solid for b in buildings)
    pos, nor, col, fid, idx, walls, codes, labels = [], [], [], [], [], [], [], []
    offset = 0
    for i, b in enumerate(buildings):
        for (v, n, t, w, c4, lb), rgb in b.solid or ():  # 도면 기반 형태 (ADR-0031)
            pos.append(v)
            nor.append(n)
            col.append(np.tile(np.array([*rgb, 255], dtype=np.uint8), (len(v), 1)))
            fid.append(np.full(len(v), i, dtype=np.float32))
            walls.append(w)
            codes.append(c4)
            labels.append(lb)
            idx.append(t + offset)
            offset += len(v)
        if b.solid:
            continue
        poly = b.footprint.simplify(simplify, preserve_topology=True) if simplify else b.footprint
        if poly.is_empty or poly.geom_type != "Polygon":
            poly = b.footprint
        poly = orient(poly, sign=1.0)
        cores = core_segments(poly, b.entrances, b.facade.corridor is not None) \
            if facade and b.entrances and b.facade is not None else []
        parts = [_ring_walls(*_wall_ring(np.asarray(ring.coords), b, cores), b.facade, cores)
                 for ring in (poly.exterior, *poly.interiors)]
        app = b.appearance
        wall_color = np.array(app.wall if app is not None and app.wall else b.color, dtype=np.uint8)
        roof_color = (np.array(b.color) * 0.9).astype(np.uint8)
        pieces = [(part, False, app) for part in parts]  # (메시, 지붕인지, 지붕 색 관찰)
        pieces.append((_flat_attrs(*(roof_mesh(poly, b.roof) if b.roof is not None else _roof(poly, b.top_z))), True, app))
        if facade:  # 현관 상자는 창을 그리는 근경·중간 타일에만 (문은 셰이더가 그린다, ADR-0023)
            style_id = b.facade.style_id if b.facade is not None else 0
            for ves in b.entrances:
                pieces.append((vestibule_walls(ves, style_id), False, app))
                look = Appearance(roof_top=ves.roof_color) if ves.roof_color else app
                pieces.append((_flat_attrs(*_roof(ves.polygon, ves.top_z)), True, look))
        for (v, n, t, w, c4, lb), is_roof, look in pieces:
            if len(v) == 0:
                continue
            pos.append(v)
            nor.append(n)
            if is_roof:
                col.append(_roof_colors(n, roof_color, look))
            else:
                col.append(np.tile(np.append(wall_color, 255), (len(v), 1)))
            fid.append(np.full(len(v), i, dtype=np.float32))
            walls.append(w)
            codes.append(c4)
            labels.append(lb)
            idx.append(t + offset)
            offset += len(v)
    if not pos:
        return None
    attributes = None
    if facade:
        attributes = {"_WALL": np.vstack(walls).astype(np.float32), "_FACADE": np.vstack(codes).astype(np.uint8)}
        label = np.concatenate(labels)
        if label.any():
            attributes["_LABEL"] = label
    return Primitive(
        positions=np.vstack(pos),
        normals=np.vstack(nor),
        indices=np.concatenate(idx).astype(np.uint32),
        material=material,
        colors=np.vstack(col).astype(np.uint8),
        feature_ids=np.concatenate(fid),
        feature_count=len(buildings),
        attributes=attributes,
    )


def _flat_attrs(v, n, t):
    """창이 없는 면(지붕)의 메시 + 빈 창 속성."""
    return v, n, t, np.zeros((len(v), 2), dtype=np.float32), np.zeros((len(v), 4), dtype=np.uint8),         np.zeros(len(v), dtype=np.uint16)


def _roof_colors(normals: np.ndarray, default: np.ndarray, app: Appearance | None) -> np.ndarray:
    """지붕 정점 색. 관찰한 색이 있으면 경사면(띠 안쪽 벽 포함)·평평한 면을 나눠 칠한다 (ADR-0023)."""
    rgba = np.tile(np.append(default, 255), (len(normals), 1)).astype(np.uint8)
    if app is None:
        return rgba
    flat = normals[:, 2] > 0.999
    if app.roof_top:
        rgba[flat, :3] = app.roof_top
    if app.roof:
        rgba[~flat, :3] = app.roof
    return rgba


def footprints_union(buildings: list[Building]):
    if not buildings:
        return shapely.GeometryCollection()
    return shapely.union_all([b.footprint for b in buildings])
