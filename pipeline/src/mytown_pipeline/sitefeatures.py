"""대지 바닥 보정 (ADR-0023 2·7장, DR-03-2).

아파트 단지·학교·공원·운동장 같은 대지 안 차로·주차장·포장 마당·화단·퍼걸러·놀이터·운동장 바닥은 원자료(도로·지표
피복)에 없다. 운영자가 허용한 자료를 열람해 관찰한 윤곽을 지역 보정 자료 `regions/<동>/corrections/site-features.json`
에 EPSG:5179 좌표로 적고, 제작 때마다 지면 그림(텍스처)에만 칠한다 — 지형 높이는 바꾸지 않는다(ADR-0018). 모두 추정값이다.

칠하는 순서: 지표 피복 → 화단(planting) → 단지 차로(driveway) → 포장(paved) → 트랙(track) → 운동장(field) →
체육 코트(court) → 놀이터(playground) → 섬 화단(planting + island) → 주차 칸(parking) → 퍼걸러(pergola) →
공공 도로 길가·보도(원자료·추정) → 차량 출입구(entrance) → 공공 도로 차도 → 건물 바닥. 같은 종류는 파일 순서대로.
트랙은 바깥 고리 전체 면으로 적고, 안쪽 운동장·필드 면이 그 위에 칠해진다. 포장·트랙·운동장·코트·놀이터는 관찰한
대표색(`color`, #rrggbb)을 적을 수 있다(없으면 종류별 기본색).
둘레 화단은 넉넉히 그려도 차로·포장이 덮고, 주차장 안 나무 섬·화분대는 `island: true` 로 적어 차로 위에 다시 칠한다.

차량 출입구(entrance): 단지 차로가 공공 도로의 길가·보도를 지나 차도에 닿는 자리. 길가·보도는 단지 바닥보다 나중에
칠하므로 그대로 두면 출입구가 보도로 막혀 보인다. entrance 면은 길가·보도 위, 차도 아래에 차로 색으로 다시 칠한다 —
단지 차로 끝에서 차도 안쪽까지 넉넉히 그리면 차도가 덮는다. 출입구를 가로지르는 횡단보도(crosswalk)는 노면표시처럼
흰 줄무늬(근경 노면표시 메시, 줄무늬 폭·간격은 횡단보도 규격 일반값)로 긋는다. 줄무늬는 면의 짧은 축(차가 드나드는
방향)과 나란하다.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import shapely
from shapely import affinity

SITE_FILE = "corrections/site-features.json"
CLASSES = ("planting", "paved", "driveway", "parking", "pergola", "entrance", "crosswalk",
           "playground", "field", "track", "court")  # 자료의 종류
# 칠하는 순서 (island = 섬 화단)
PAINT_ORDER = ("planting", "driveway", "paved", "track", "field", "court", "playground", "island", "parking", "pergola")
COLORABLE = ("paved", "playground", "field", "track", "court")  # 관찰한 대표색(color)을 적을 수 있는 종류
OVER_ROAD = ("entrance",)  # 공공 도로 길가·보도 위, 차도 아래에 칠하는 종류
DEFAULT_STALL_M = 2.5  # 주차 칸 너비 (주차장법 시행규칙 일반형 2.5 m × 5.0 m)


@dataclass(frozen=True)
class SiteFeature:
    site: str
    fid: str
    cls: str
    coords: tuple[tuple[float, float], ...]  # EPSG:5179 외곽 꼭짓점
    stall: float | None = None  # parking: 칸 너비 m
    island: bool = False  # planting: 차로·포장 위에 다시 칠하는 섬 화단
    color: tuple[int, int, int] | None = None  # COLORABLE: 관찰한 대표색. None 이면 종류별 기본색


@dataclass(frozen=True)
class SiteSet:
    source: str
    observed_at: str
    sites: tuple[tuple[str, str], ...]  # (단지 ID, 이름)
    features: tuple[SiteFeature, ...]
    file_hash: str

    def report(self) -> dict:
        by = {c: sum(f.cls == c for f in self.features) for c in CLASSES}
        islands = sum(f.island for f in self.features)
        return {"file": SITE_FILE, "source": self.source, "observedAt": self.observed_at,
                "sites": [{"id": i, "name": n} for i, n in self.sites], "features": len(self.features),
                "byClass": {c: n for c, n in by.items() if n}, **({"islands": islands} if islands else {}),
                "areaM2": {c: round(sum(shapely.Polygon(f.coords).area for f in self.features if f.cls == c), 1)
                           for c in CLASSES if by[c]}}

    def _polys(self, cls: str, origin: tuple[float, float]) -> list:
        return [affinity.translate(shapely.Polygon(f.coords), -origin[0], -origin[1])
                for f in self.features if f.cls == cls]

    def over_road(self, origin: tuple[float, float]) -> list:
        """공공 도로 길가·보도 위에 다시 칠할 차량 출입구 면 (지역 좌표 Polygon)."""
        return [g for cls in OVER_ROAD for g in self._polys(cls, origin)]

    def crosswalks(self, origin: tuple[float, float]) -> list:
        """출입구 횡단보도 면 (지역 좌표 Polygon). 줄무늬는 zebra_lines 로."""
        return self._polys("crosswalk", origin)

    def local(self, origin: tuple[float, float]) -> list[tuple[str, object, float | None, tuple | None]]:
        """지면 그림 층: (칠하기 종류, 지역 좌표 Polygon, 칸 너비, 대표색) — PAINT_ORDER 순서로. 섬 화단의 종류는 'island'."""
        out = []
        for cls in PAINT_ORDER:
            for f in self.features:
                if ("island" if f.island else f.cls) == cls:
                    poly = affinity.translate(shapely.Polygon(f.coords), -origin[0], -origin[1])
                    out.append((cls, poly, f.stall, f.color))
        return out


def load_site_features(region_dir: Path) -> SiteSet | None:
    """지역 단지 바닥 보정 자료를 읽는다. 없으면 None. 형식이 틀리면 제작을 멈춘다(틀린 항목을 조용히 빼지 않음)."""
    path = Path(region_dir) / SITE_FILE
    if not path.exists():
        return None
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    if raw.get("kind") != "site-features":
        raise ValueError(f"{path}: kind 가 site-features 가 아님")
    if raw.get("basis") != "estimated":
        raise ValueError(f"{path}: 관찰로 그린 바닥 윤곽은 basis 'estimated' 여야 함 (AG-06)")
    if raw.get("crs") != "EPSG:5179":
        raise ValueError(f"{path}: crs 는 EPSG:5179 여야 함")
    sites, feats = [], []
    seen_sites = set()
    for site in raw.get("sites", []):
        sid = str(site.get("id") or "")
        if not sid or sid in seen_sites:
            raise ValueError(f"{path}: 대지 id {sid!r} 가 비었거나 두 번 있음")
        seen_sites.add(sid)
        sites.append((sid, str(site.get("name", ""))))
        seen = set()
        for f in site.get("features", []):
            fid = str(f.get("id") or "")
            where = f"{path}: {sid}/{fid}"
            if not fid or fid in seen:
                raise ValueError(f"{where}: 항목 id 가 비었거나 두 번 있음")
            seen.add(fid)
            cls = f.get("class")
            if cls not in CLASSES:
                raise ValueError(f"{where}: 종류 {cls!r} 는 {CLASSES} 가 아님")
            coords = tuple((float(x), float(y)) for x, y in f.get("polygon", []))
            if len(coords) < 3:
                raise ValueError(f"{where}: 꼭짓점이 3개보다 적음")
            poly = shapely.Polygon(coords)
            if not poly.is_valid or poly.area <= 0:
                raise ValueError(f"{where}: 올바른 다각형이 아님 (꼬임·면적 0)")
            stall = None
            if cls == "parking":
                stall = float(f.get("stallM", DEFAULT_STALL_M))
                if not stall > 0:
                    raise ValueError(f"{where}: stallM 은 0보다 커야 함")
            elif "stallM" in f:
                raise ValueError(f"{where}: stallM 은 parking 에만 씀")
            island = f.get("island", False)
            if not isinstance(island, bool):
                raise ValueError(f"{where}: island 는 true/false")
            if island and cls != "planting":
                raise ValueError(f"{where}: island 는 planting 에만 씀")
            color = None
            if "color" in f:
                if cls not in COLORABLE:
                    raise ValueError(f"{where}: color 는 {COLORABLE} 에만 씀")
                color = _rgb(where, f["color"])
            feats.append(SiteFeature(site=sid, fid=fid, cls=cls, coords=coords, stall=stall, island=island,
                                     color=color))
    return SiteSet(source=str(raw["source"]), observed_at=str(raw["observedAt"]), sites=tuple(sites),
                   features=tuple(feats), file_hash=hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())


def _rgb(where: str, v) -> tuple[int, int, int]:
    s = str(v)
    if len(s) != 7 or s[0] != "#" or any(c not in "0123456789abcdef" for c in s[1:]):
        raise ValueError(f"{where}: 색 {v!r} 는 소문자 #rrggbb 가 아님")
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def stripe_lines(poly, spacing: float) -> list:
    """다각형의 최소 외접 사각형 긴 축을 따라 spacing 간격으로 짧은 축과 나란한 선 (주차 칸 선·시렁 무늬).

    양 끝(사각형 변)에는 선을 두지 않는다. 다각형 안쪽 부분만 돌려준다.
    """
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return []
    c = list(r.exterior.coords)[:4]
    e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1])
    e2 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l1, l2 = (e1[0] ** 2 + e1[1] ** 2) ** 0.5, (e2[0] ** 2 + e2[1] ** 2) ** 0.5
    if l1 >= l2:  # 긴 변 c0→c1, 선은 c0→c3 방향
        o, long_v, long_l, short_v = c[0], e1, l1, (c[3][0] - c[0][0], c[3][1] - c[0][1])
    else:
        o, long_v, long_l, short_v = c[1], e2, l2, (c[0][0] - c[1][0], c[0][1] - c[1][1])
    n = int(long_l // spacing)
    if long_l - n * spacing < 1e-6:
        n -= 1
    out = []
    for k in range(1, n + 1):
        t = k * spacing / long_l
        p0 = (o[0] + long_v[0] * t, o[1] + long_v[1] * t)
        seg = shapely.LineString([p0, (p0[0] + short_v[0], p0[1] + short_v[1])]).intersection(poly)
        if not seg.is_empty:
            out.append(seg)
    return out


def zebra_lines(poly, stripe_m: float, gap_m: float) -> list:
    """횡단보도 줄무늬 가운데선: 최소 외접 사각형의 짧은 축(차가 드나드는 방향)과 나란하고 긴 축을 따라 가운데 맞춤으로
    stripe_m + gap_m 간격. 양 끝 줄무늬가 면 안에 들도록 하고, 다각형 안쪽 부분만 돌려준다."""
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return []
    c = list(r.exterior.coords)[:4]
    e1 = (c[1][0] - c[0][0], c[1][1] - c[0][1])
    e2 = (c[2][0] - c[1][0], c[2][1] - c[1][1])
    l1, l2 = (e1[0] ** 2 + e1[1] ** 2) ** 0.5, (e2[0] ** 2 + e2[1] ** 2) ** 0.5
    if l1 >= l2:
        o, long_v, long_l, short_v = c[0], e1, l1, (c[3][0] - c[0][0], c[3][1] - c[0][1])
    else:
        o, long_v, long_l, short_v = c[1], e2, l2, (c[0][0] - c[1][0], c[0][1] - c[1][1])
    pitch = stripe_m + gap_m
    n = int((long_l - stripe_m) // pitch) + 1 if long_l >= stripe_m else 0
    start = (long_l - (n - 1) * pitch) / 2
    out = []
    for k in range(n):
        t = (start + k * pitch) / long_l
        p0 = (o[0] + long_v[0] * t, o[1] + long_v[1] * t)
        seg = shapely.LineString([p0, (p0[0] + short_v[0], p0[1] + short_v[1])]).intersection(poly)
        for part in getattr(seg, "geoms", [seg]):
            if part.geom_type == "LineString" and part.length > 1e-6:
                out.append(part)
    return out
