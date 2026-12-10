"""버스 정류소 (ADR-0020): 경기버스정보 '경기도_정류소 조회' 주변정류소 목록 → 좌표 검사 → 정류소 표지 모형.

원자료는 경위도 칸(1/160° × 1/200°)마다 칸 중심에서 한 번 조회한 응답 그대로다
(data/raw/_shared/gbis/stations/cells/<i>_<j>.json.gz, tools/fetch-gbis.mjs). manifest.json 에 칸별 해시·건수·받은 날과
동(법정동 코드)별 칸 목록이 있다. 동 빌드는 자기 동의 칸을 모두 받았을 때만 정류소를 놓고, 입력 해시에는 이 동에 속한
정류소와 받은 날만 넣는다 — 다른 동을 더 받아도 이 동은 다시 만들지 않는다(DR-05).

- 좌표는 WGS84 경위도다(응답 값 범위로 확인). 대한민국 범위 밖 값은 뺀다.
- 좌표 검사(제작 지침 2절): 동 안 점의 도로중심선까지 거리 중앙값과 건물 안쪽 깊이 찍힌 비율. 기준을 넘으면 그 동에는
  정류소를 하나도 놓지 않는다(CN-05). 건물 윤곽 가장자리에 걸린 점(건물에 붙은 길가 정류소)은 판정에 넣지 않는다.
  통과해도 건물 안에 찍힌 점은 깊이와 상관없이 놓지 않는다.
- 원자료에 시설 형태(쉘터·지주형)와 치수가 없다. 근거 없이 쉘터를 만들지 않고(CN-05), 정류소마다 지주형 표지 하나를
  세운다(가정). 표지는 가장 가까운 차도 면 쪽을 본다(추정).
- 표지는 지도 기호로 그린다: 지도에서 정류소로 알아보도록 청색 표지판 양면에 흰 버스 그림(앞모습)을 넣고, 지주·판을
  실제 일반 치수보다 조금 크게 그린다(과장 — 치수는 모두 가정값, 시설 정보에 estimated). 버스 그림은 실제 표지 도안이
  아니다(ADR-0020 결정 5).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely

from .config import BuildParams
from .crs import lonlat_to_5179
from .facilities import GRAY, UP, _Mesh, heading_deg

SHARED_DIR = "data/raw/_shared/gbis/stations"
SOURCE_ID = "gg-bus-stations"
OPERATION = "getBusStationAroundListv2"
SOURCE = f"{SOURCE_ID}:{OPERATION}"
LON_RANGE, LAT_RANGE = (124.0, 132.0), (33.0, 39.0)  # 대한민국 범위 (경위도)
# 동 안의 점이 이보다 적으면 중앙값·비율이 뜻이 없어 동 단위 판정을 하지 않는다 (건물 안 점은 그래도 뺀다)
CHECK_MIN_POINTS = 5
# 차도 면 안쪽에 찍혔지만 가장자리에서 이 거리 안이면 길가 정류소로 보고 차도 안쪽을 향하게 한다 (차도 폭은 대부분 추정값)
INSIDE_EDGE_MAX_M = 5.0

# 표지 모양·치수는 원자료에 없어 가정한 값이다. 지도에서 알아보기 쉽게 실제 일반 치수보다 조금 크게 그린다 (과장, ADR-0020 결정 5).
# 2026-12-09 이전: 지주 반지름 4.5 cm, 표지판 0.6 × 0.6 m(가운데 흰 네모), 안내판 0.5 × 0.9 m, 높이 2.7 m — 지도에서 잘 안 보였다.
POLE_R = 0.06  # 지주 반지름 (지름 12 cm)
SIGN = (0.9, 0.9, 0.08)  # 표지판 (가로, 세로, 두께) m
BOARD = (0.6, 1.1, 0.05)  # 노선 안내판
BOARD_CENTER_M = 1.5  # 안내판 가운데 높이
BOARD_BAND_M = 0.16  # 안내판 위 청색 띠 높이
# 표지판 양면의 버스 그림 (앞모습, 지도 기호): (가로 위치, 세로 위치, 가로, 세로, 색) — 표지판 가운데 기준 m.
# 앞뒤가 대칭인 앞모습이라 뒷면에서 보아도 같은 모양이다. 겹친 판은 한 겹마다 두께를 LAYER_M씩 더해 앞뒤로 내민다.
LAYER_M = 0.015
SIGN_COLOR = (25, 105, 200, 255)
MARK_COLOR = (245, 247, 250, 255)
BOARD_COLOR = (228, 232, 236, 255)
BUS_GLYPH = (  # (u, v, 가로, 세로, 색, 겹)
    (0.0, 0.04, 0.52, 0.46, MARK_COLOR, 1),  # 차체
    (-0.17, -0.23, 0.11, 0.09, MARK_COLOR, 1),  # 바퀴
    (0.17, -0.23, 0.11, 0.09, MARK_COLOR, 1),
    (0.0, 0.13, 0.42, 0.18, SIGN_COLOR, 2),  # 앞 유리
    (-0.16, -0.09, 0.08, 0.06, SIGN_COLOR, 2),  # 전조등
    (0.16, -0.09, 0.08, 0.06, SIGN_COLOR, 2),
)


def _num(v) -> float:
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return math.nan
    return x if math.isfinite(x) and x != 0 else math.nan


def _text(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s if s and s.lower() not in {"null", "none"} else None


def _cell_key(name: str) -> tuple[int, int]:
    i, j = name.split("_")
    return int(i), int(j)


def _id_key(sid: str):
    """정류소 ID 순서: 숫자는 값 순, 그 밖은 글자 순 (같은 입력이면 같은 순서)."""
    return (0, int(sid), "") if sid.isdigit() else (1, 0, sid)


def _stations(gz_bytes: bytes) -> list[dict]:
    """칸 응답 본문 → 정류소 행. 결과 없음(코드 4)은 빈 목록."""
    response = json.loads(gzip.decompress(gz_bytes).decode("utf-8")).get("response") or {}
    rows = (response.get("msgBody") or {}).get("busStationAroundList")
    if isinstance(rows, dict):  # 한 곳뿐이면 목록이 아니라 항목 하나로 온다
        rows = [rows]
    return [r for r in (rows or []) if isinstance(r, dict)]


@dataclass(frozen=True)
class StopRecord:
    id: str  # 정류소아이디 (stationId)
    name: str | None  # 정류소명
    number: str | None  # 정류소번호 (mobileNo)
    center: bool | None  # 중앙차로 여부 (centerYn)
    area: str | None  # 정류소 위치 지역명 (regionName)
    x: float  # EPSG:5179
    y: float


@dataclass
class StopData:
    """동 하나가 읽은 정류소 자료. status: ready · missing(자료 없음) · notFetched(이 동은 안 받음) ·
    incomplete(칸을 덜 받음) · filesMissing(칸 파일이 빠짐) · error(칸을 읽지 못함)"""

    status: str
    records: list[StopRecord] = field(default_factory=list)
    coverage: str | None = None  # "cells:29:2026-12-08~2026-12-08" (칸 수, 처음~마지막 받은 날)
    fetched_on: str | None = None
    counts: dict = field(default_factory=dict)
    note: str | None = None


class BusStopSource:
    """받은 정류소 칸 묶음. 동마다 그 동의 칸만 읽는다 (칸은 이웃 동과 함께 쓴다)."""

    def __init__(self, raw_dir: Path):
        self.dir = raw_dir
        self.manifest_path = raw_dir / "manifest.json"

    @classmethod
    def from_repo(cls, root: Path) -> "BusStopSource":
        return cls(root / SHARED_DIR)

    def manifest(self) -> dict | None:
        return json.loads(self.manifest_path.read_text(encoding="utf-8")) if self.manifest_path.exists() else None

    def fetched_regions(self) -> list[str]:
        """칸을 모두 받은 동의 법정동 코드 (제작 시작 때 알림용)."""
        m = self.manifest() or {}
        cells = m.get("cells") or {}
        return sorted(code for code, r in (m.get("regions") or {}).items() if all(n in cells for n in r.get("cells") or []))

    def read(self, code: str | None) -> StopData:
        """이 동(법정동 8자리)의 칸을 읽는다. 정류소는 버스 정류소 ID 순, 같은 정류소가 여러 칸에 오면 앞 칸의 것 하나만."""
        m = self.manifest()
        if m is None:
            return StopData("missing")
        reg = (m.get("regions") or {}).get(str(code or "")[:8])
        if reg is None:
            return StopData("notFetched")
        cells = m.get("cells") or {}
        names = sorted(reg.get("cells") or [], key=_cell_key)
        lacking = [n for n in names if n not in cells]
        if lacking:
            return StopData("incomplete", note=f"칸 {len(names)}개 중 {len(lacking)}개를 아직 받지 않음 (tools/fetch-gbis.mjs 로 이어 받기)")
        gone = [n for n in names if not (self.dir / "cells" / f"{n}.json.gz").is_file()]
        if gone:
            return StopData("filesMissing", note=f"칸 파일 {len(gone)}개가 없음 (옮기다 빠졌거나 지움 — tools/fetch-gbis.mjs --refresh)")
        counts: Counter = Counter()
        seen: dict[str, tuple[dict, float, float]] = {}
        for n in names:
            data = (self.dir / "cells" / f"{n}.json.gz").read_bytes()
            if hashlib.sha256(data).hexdigest() != cells[n].get("sha256"):
                return StopData("error", note=f"칸 {n}: 해시가 manifest 와 다름 — 다시 받아 주세요 (tools/fetch-gbis.mjs --refresh)")
            try:
                rows = _stations(data)
            except (OSError, ValueError, AttributeError) as err:
                return StopData("error", note=f"칸 {n}: 읽지 못함 — {err}")
            for r in rows:
                counts["read"] += 1
                sid = _text(r.get("stationId"))
                if sid is None:
                    counts["noId"] += 1
                    continue
                if sid in seen:  # 이웃 칸의 조회 반경이 겹쳐 같은 정류소가 여러 번 온다
                    counts["repeatedInOverlap"] += 1
                    continue
                lon, lat = _num(r.get("x")), _num(r.get("y"))
                if math.isnan(lon) or math.isnan(lat):
                    counts["noCoordinates"] += 1
                    continue
                if not (LON_RANGE[0] <= lon <= LON_RANGE[1] and LAT_RANGE[0] <= lat <= LAT_RANGE[1]):
                    counts["outOfKorea"] += 1
                    continue
                seen[sid] = (r, lon, lat)
        records = []
        for sid in sorted(seen, key=_id_key):
            r, lon, lat = seen[sid]
            x, y = lonlat_to_5179(lon, lat)  # 한 점씩 (pyproj 가 길이 1 배열을 점 하나로 다루며 NumPy 경고를 낸다)
            yn = (_text(r.get("centerYn")) or "").upper()
            records.append(StopRecord(sid, _text(r.get("stationName")), _text(r.get("mobileNo")),
                                      {"Y": True, "N": False}.get(yn), _text(r.get("regionName")),
                                      round(float(x), 2), round(float(y), 2)))
        counts["stations"] = len(records)
        dates = sorted(str(cells[n].get("fetchedOn")) for n in names)
        return StopData("ready", records, f"cells:{len(names)}:{dates[0]}~{dates[-1]}" if dates else "cells:0",
                        dates[-1] if dates else None, dict(sorted(counts.items())))

    @staticmethod
    def hashes(data: StopData, owned: list[StopRecord]) -> dict[str, str]:
        """입력 해시용: 받은 범위와 날, 이 동에 속한 정류소(ID·좌표·이름·번호·중앙차로·지역명)."""
        if data.coverage is None:
            return {}
        rows = [[r.id, r.x, r.y, r.name, r.number, r.center, r.area] for r in sorted(owned, key=lambda r: _id_key(r.id))]
        return {"gbis/stations/coverage": data.coverage,
                "gbis/stations/records": hashlib.sha256(
                    json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()}

    @staticmethod
    def report(data: StopData) -> dict:
        """이 동의 제작 보고용 (다른 동의 받은 날은 넣지 않는다 — 입력 해시에 없는 값이므로)."""
        out = {"status": data.status}
        if data.note:
            out["note"] = data.note
        if data.coverage is not None:
            out.update(api=OPERATION, crs="EPSG:4326", crsBasis="응답 좌표 x·y 의 값 범위(경위도)로 확인",
                       coverage=data.coverage, fetchedOn=data.fetched_on, counts=data.counts)
        return out


# ── 동 안의 정류소: 좌표 검사·방향·모형 ─────────────────────────


@dataclass
class Stop:
    id: str
    name: str | None
    number: str | None
    center: bool | None
    area: str | None
    xy: np.ndarray  # 지역 좌표
    height: float = 0.0
    facing: np.ndarray = field(default_factory=lambda: np.array([0.0, 1.0]))
    heading_basis: str = "missing"
    heading_note: str = ""


def _unit(v) -> np.ndarray:
    n = math.hypot(float(v[0]), float(v[1]))
    return np.asarray(v, dtype=np.float64) / n if n > 1e-9 else np.array([0.0, 1.0])


class BusStops:
    """동 안의 버스 정류소. read() 뒤 stops 는 정류소 ID 순."""

    def __init__(self, params: BuildParams):
        self.P = params
        self.counts: Counter = Counter()
        self.check: dict = {}
        self.stops: list[Stop] = []

    def read(self, records: list[StopRecord], origin, centerlines, footprints, roads, directions, water=None) -> "BusStops":
        """records: 이 동에 속한 정류소(EPSG:5179). centerlines: 도로중심선(지역 좌표) 목록. footprints: 건물 바닥,
        roads: 차도 면 (표지 방향, 지역 좌표). directions: RoadDirections. water: 하천 면 — 그 위(다리 위)의 정류소는
        다리 상판을 아직 그리지 않아(ADR-0019 보류) 물 위에 서 버리므로 놓지 않는다 (가로등과 같은 규칙)."""
        P = self.P
        if not records:
            return self
        records = sorted(records, key=lambda r: _id_key(r.id))
        ox, oy = origin
        x = np.array([r.x - ox for r in records], dtype=np.float64)
        y = np.array([r.y - oy for r in records], dtype=np.float64)
        lines = [c for c in centerlines if c is not None and not c.is_empty]
        network = shapely.MultiLineString([g for c in lines for g in getattr(c, "geoms", [c])]) if lines else None
        if footprints is not None and not footprints.is_empty:
            shapely.prepare(footprints)
        else:
            footprints = None
        road_area = roads if roads is not None and not roads.is_empty else None
        if road_area is not None:
            shapely.prepare(road_area)
        if water is not None and not water.is_empty:
            shapely.prepare(water)
        else:
            water = None
        inside = shapely.contains_xy(footprints, x, y) if footprints is not None else np.zeros(len(records), dtype=bool)
        # 건물 안 점이 가장자리에서 얼마나 안쪽인지: 가장자리에 걸린 점은 건물에 붙은 길가 정류소, 깊은 점은 잘못된 좌표로 본다
        depth = np.zeros(len(records))
        if inside.any():
            depth[inside] = shapely.distance(shapely.points(np.column_stack([x[inside], y[inside]])), footprints.boundary)
        deep = inside & (depth > P.busstop_building_edge_m)
        self.check = self._check(x, y, inside, deep, network)
        if not self.check["passed"]:
            self.counts["rejectedByCheck"] += len(records)
            return self
        wet = shapely.contains_xy(water, x, y) if water is not None else np.zeros(len(records), dtype=bool)
        for r, xi, yi, ins, dp, w in zip(records, x, y, inside, deep, wet):
            if ins:
                self.counts["insideBuilding" if dp else "insideBuildingEdge"] += 1
                continue
            if w:
                self.counts["onWaterBridgeNotDrawn"] += 1
                continue
            stop = Stop(r.id, r.name, r.number, r.center, r.area, np.array([xi, yi]), P.busstop_sign_height_m)
            self._face(stop, road_area, directions)
            self.counts["placed"] += 1
            self.counts[f"heading:{stop.heading_basis}"] += 1
            if stop.center:
                self.counts["centerLane"] += 1
            self.stops.append(stop)
        return self

    def _check(self, x, y, inside, deep, network) -> dict:
        """좌표 정확도 검사 (제작 지침 2절): 도로중심선까지 거리, 건물 안쪽 깊이 찍힌 비율."""
        P = self.P
        n = int(x.size)
        out = {"points": n, "maxInsideBuildingRatio": P.busstop_max_inside_building_ratio,
               "buildingEdgeM": P.busstop_building_edge_m,
               "maxMedianCenterlineM": P.busstop_max_median_centerline_m, "minPointsToJudge": CHECK_MIN_POINTS}
        ratio = float(deep.mean())
        out["insideBuildingRatio"] = round(float(inside.mean()), 4)  # 가장자리에 걸린 점 포함 (기록용)
        out["deepInsideBuildingRatio"] = round(ratio, 4)  # 판정에 쓰는 값
        if network is None:
            return {**out, "passed": False, "reason": "도로중심선이 없어 거리를 잴 수 없음"}
        dist = shapely.distance(shapely.points(np.column_stack([x, y])), network)
        med = float(np.median(dist))
        out.update(centerlineM={"p10": round(float(np.percentile(dist, 10)), 2), "median": round(med, 2),
                                "p90": round(float(np.percentile(dist, 90)), 2)})
        if n < CHECK_MIN_POINTS:
            return {**out, "passed": True, "note": f"동 안의 점이 {n}개뿐이라 동 단위 판정을 하지 않음 (건물 안 점만 뺌)"}
        reasons = []
        if ratio > P.busstop_max_inside_building_ratio:
            reasons.append(f"건물 안쪽 깊이(가장자리에서 {P.busstop_building_edge_m:g} m 넘게) 찍힌 점 {ratio:.0%}"
                           f" > {P.busstop_max_inside_building_ratio:.0%}")
        if med > P.busstop_max_median_centerline_m:
            reasons.append(f"도로중심선까지 거리 중앙값 {med:.1f} m > {P.busstop_max_median_centerline_m:g} m")
        if reasons:
            return {**out, "passed": False, "reason": "; ".join(reasons)}
        return {**out, "passed": True}

    def _face(self, stop: Stop, road_area, directions) -> None:
        """표지가 보는 쪽: 가장 가까운 차도 면 쪽 (추정)."""
        P = self.P
        pt = shapely.Point(*stop.xy)
        if road_area is not None:
            if not shapely.contains_xy(road_area, *stop.xy):
                line = shapely.shortest_line(pt, road_area)
                d = float(line.length)
                if 1e-3 < d <= P.busstop_road_max_m:
                    (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
                    stop.facing = _unit([bx - ax, by - ay])
                    stop.heading_basis = "estimated"
                    stop.heading_note = f"가장 가까운 차도 면 쪽 ({d:.1f} m)"
                    return
            else:
                line = shapely.shortest_line(pt, road_area.boundary)
                d = float(line.length)
                if 1e-3 < d <= INSIDE_EDGE_MAX_M:
                    (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
                    stop.facing = _unit([ax - bx, ay - by])
                    stop.heading_basis = "estimated"
                    stop.heading_note = f"차도 면 가장자리 안쪽 {d:.1f} m에 찍혀 있어 길가 정류소로 보고 차도 안쪽을 향하게 함"
                    return
        d = directions.at(*stop.xy) if directions is not None else None
        if d is not None:
            stop.facing = np.array([-d[1], d[0]])
            stop.heading_note = ("차도 면 한가운데에 찍혀 있어 어느 쪽인지 모름 — 도로와 직각으로 그림"
                                 if road_area is not None and shapely.contains_xy(road_area, *stop.xy)
                                 else f"{P.busstop_road_max_m:g} m 안에 차도 면이 없음 — 가까운 도로와 직각으로 그림")
        else:
            stop.heading_note = "가까운 도로를 찾지 못함 — 북쪽으로 그림"
        stop.heading_basis = "missing"

    def info(self, stop: Stop) -> dict:
        lane = "" if stop.center is None else f" ({'중앙차로' if stop.center else '일반'})"
        return {
            "id": stop.id,
            "kind": "busStop",
            "name": ({"value": stop.name, "basis": "source", "source": SOURCE} if stop.name else
                     {"value": None, "basis": "missing", "note": "원자료에 정류소 이름이 없음"}),
            "detail": {"value": f"버스 정류소{lane}" + (f" · {stop.area}" if stop.area else ""), "basis": "source",
                       "source": SOURCE, "note": "중앙차로 여부와 지역명은 원자료 값 (centerYn, regionName)"},
            "stopNo": ({"value": stop.number, "basis": "source", "source": SOURCE} if stop.number else
                       {"value": None, "basis": "missing", "note": "원자료에 정류소번호가 없음"}),
            "heightM": {"value": stop.height, "basis": "estimated", "source": SOURCE,
                        "note": f"원자료에 시설 형태·치수가 없어 지주형 정류소 표지 높이 {stop.height:g} m를 가정 — 지도에서"
                                f" 알아보기 쉽게 표지판({SIGN[0]:g} × {SIGN[1]:g} m)·지주를 일반 치수보다 조금 크게 그림."
                                " 판의 버스 그림은 지도 기호(실제 표지 도안 아님). 쉘터(승차대)가 있는지는 자료가 없어 그리지 않음"},
            "headingDeg": {"value": heading_deg(stop.facing) if stop.heading_basis != "missing" else None,
                           "basis": stop.heading_basis, "note": stop.heading_note},
            "postId": {"value": None, "basis": "missing", "note": "정류소 표지는 자기 지주에 달려 있음 — 따로 지주 자료가 없음"},
        }

    def report(self) -> dict:
        P = self.P
        return {
            "check": self.check,
            "counts": dict(sorted(self.counts.items())),
            "assumed": {"signHeightM": P.busstop_sign_height_m, "signM": list(SIGN[:2]), "poleRadiusM": POLE_R,
                        "boardM": list(BOARD[:2]), "roadMaxM": P.busstop_road_max_m,
                        "insideEdgeMaxM": INSIDE_EDGE_MAX_M, "buildingEdgeM": P.busstop_building_edge_m},
            "model": "지주형 정류소 표지 (지주·버스 그림 표지판·노선 안내판) — 지도에서 알아보기 쉽게 일반 치수보다 조금 크게"
                     " 그림(과장), 버스 그림은 지도 기호. 쉘터·의자 등 시설 형태 자료 없음",
        }


def stop_assembly(mesh: _Mesh, stop: Stop, fid: int, ground) -> float:
    """지주·버스 그림 표지판·노선 안내판을 mesh 에 더하고 가장 높은 z 를 돌려준다. ground(x, y) → 지면 높이."""
    g = float(ground(*stop.xy))
    top = g + stop.height
    f = np.array([stop.facing[0], stop.facing[1], 0.0])
    side = np.cross(UP, f)
    mesh.pole(stop.xy, g - 0.3, top, POLE_R, GRAY, fid)
    # 판은 지주의 차도 쪽 면에 붙인다. 판 면이 차도 쪽(f)을 본다 — 가로축 side, 세로축 UP, 두께축 f
    sign_c = np.array([*(stop.xy + stop.facing * (POLE_R + SIGN[2] / 2)), top - SIGN[1] / 2])
    mesh.box(sign_c, side, UP, f, SIGN, SIGN_COLOR, fid)
    # 버스 그림: 표지판보다 조금 두꺼운 판을 겹쳐 앞뒤 두 면에 함께 보인다
    for u, v, w, h, color, layer in BUS_GLYPH:
        mesh.box(sign_c + side * u + UP * v, side, UP, f, (w, h, SIGN[2] + 2 * LAYER_M * layer), color, fid)
    board_c = np.array([*(stop.xy + stop.facing * (POLE_R + BOARD[2] / 2)), g + BOARD_CENTER_M])
    mesh.box(board_c, side, UP, f, BOARD, BOARD_COLOR, fid)
    band_c = board_c + UP * ((BOARD[1] - BOARD_BAND_M) / 2)
    mesh.box(band_c, side, UP, f, (BOARD[0], BOARD_BAND_M, BOARD[2] + 2 * LAYER_M), SIGN_COLOR, fid)
    return top + 0.05
