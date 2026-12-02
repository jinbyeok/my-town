"""건물: 외곽 돌출 메시와 건물 정보 (PR-04, FR-05, DT-02-1).

높이 근거 (앞의 것이 있으면 그것을 쓴다, ADR-0009):
- 건축물대장 표제부 높이(m). 대장 건물과 도형의 연결이 확실하면 출처 값, 면적 대조로 이었으면 추정값.
- 원자료(브이월드)에 높이(m)가 있으면 출처 값(source).
- 대장 지상층수 → 브이월드 지상층수 × 층고로 계산한 추정값(estimated).
- 모두 없으면 1층으로 가정한 추정값(estimated) + '층수 정보 없음' 메모.
기준면: 외곽 꼭짓점 지면 높이의 중앙값. 바닥은 최저 지면보다 0.3 m 아래까지 내려 틈을 없앤다.
"""

from __future__ import annotations

from dataclasses import dataclass

import mapbox_earcut as earcut
import numpy as np
import shapely
from shapely.geometry.polygon import orient

from .gltf import Primitive
from .register import SOURCE_ID as REGISTER_SOURCE, Match, RegisterIndex, pnu_of_building_id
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


def _num(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) and v > 0 else None


@dataclass
class Building:
    key: str
    footprint: object  # 지역 좌표 Polygon
    info: dict
    base_z: float
    top_z: float
    color: tuple[int, int, int]
    height_kind: str = "assumed"  # register | register-estimated | source | floors | assumed


class BuildingReader:
    def __init__(self, source_id: str, floor_height: float, register: RegisterIndex | None = None):
        self.source_id = source_id
        self.floor_height = floor_height
        self.register = register
        self.picks = {k: FieldPick(v) for k, v in FIELDS.items()}
        self.counts = {"total": 0, "height_register": 0, "height_source": 0, "height_from_floors": 0,
                       "height_assumed": 0, "no_id": 0, "skipped_empty": 0}

    def fields_used(self) -> dict:
        return {k: p.chosen for k, p in self.picks.items()}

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
                items.append((f"{idx:08d}", pnu_of_building_id(raw_id), self.picks["detail"].get(f.props) or "",
                              float(f.geom.area)))
            matches = self.register.match(items)
        for idx, f in enumerate(features):
            polys = [g for g in getattr(f.geom, "geoms", [f.geom]) if g.geom_type == "Polygon" and g.area > 1.0]
            if not polys:
                self.counts["skipped_empty"] += 1
                continue
            p = f.props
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
        )


def _ring_walls(coords: np.ndarray, z0: float, z1: float):
    p0 = coords[:-1]
    p1 = coords[1:]
    d = p1 - p0
    length = np.hypot(d[:, 0], d[:, 1])
    keep = length > 1e-6
    p0, p1, d, length = p0[keep], p1[keep], d[keep], length[keep]
    n = np.column_stack([d[:, 1] / length, -d[:, 0] / length, np.zeros(len(length))])
    m = len(p0)
    verts = np.empty((m * 4, 3))
    verts[0::4] = np.column_stack([p0, np.full(m, z0)])
    verts[1::4] = np.column_stack([p1, np.full(m, z0)])
    verts[2::4] = np.column_stack([p1, np.full(m, z1)])
    verts[3::4] = np.column_stack([p0, np.full(m, z1)])
    normals = np.repeat(n, 4, axis=0)
    base = np.arange(m) * 4
    tris = np.column_stack([base, base + 1, base + 2, base, base + 2, base + 3]).reshape(-1)
    return verts, normals, tris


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


def buildings_primitive(buildings: list[Building], material: int, simplify: float = 0.0) -> Primitive | None:
    pos, nor, col, fid, idx = [], [], [], [], []
    offset = 0
    for i, b in enumerate(buildings):
        poly = b.footprint.simplify(simplify, preserve_topology=True) if simplify else b.footprint
        if poly.is_empty or poly.geom_type != "Polygon":
            poly = b.footprint
        poly = orient(poly, sign=1.0)
        parts = [_ring_walls(np.asarray(poly.exterior.coords), b.base_z, b.top_z)]
        for hole in poly.interiors:
            parts.append(_ring_walls(np.asarray(hole.coords), b.base_z, b.top_z))
        roof = _roof(poly, b.top_z)
        wall_color = np.array(b.color, dtype=np.uint8)
        roof_color = (np.array(b.color) * 0.9).astype(np.uint8)
        for k, (v, n, t) in enumerate(parts + [roof]):
            if len(v) == 0:
                continue
            pos.append(v)
            nor.append(n)
            c = roof_color if k == len(parts) else wall_color
            col.append(np.tile(np.append(c, 255), (len(v), 1)))
            fid.append(np.full(len(v), i, dtype=np.float32))
            idx.append(t + offset)
            offset += len(v)
    if not pos:
        return None
    return Primitive(
        positions=np.vstack(pos),
        normals=np.vstack(nor),
        indices=np.concatenate(idx).astype(np.uint32),
        material=material,
        colors=np.vstack(col).astype(np.uint8),
        feature_ids=np.concatenate(fid),
        feature_count=len(buildings),
    )


def footprints_union(buildings: list[Building]):
    if not buildings:
        return shapely.GeometryCollection()
    return shapely.union_all([b.footprint for b in buildings])
