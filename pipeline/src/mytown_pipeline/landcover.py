"""지표 피복 (ADR-0008): 환경부 세분류 토지피복지도 SHP → 지면 종류별 다각형.

- 새 라이브러리 없이 SHP 다각형과 DBF를 직접 읽는다. 레코드 머리의 범위로 필요한 레코드만 고른다.
- 좌표계는 .prj 에서 읽어 EPSG:5179로 바꾼다.
- 세분류 코드(3자리)의 앞 두 자리(중분류)로 지면 종류를 정한다. 중분류 코드(예: 310)도 같은 규칙으로 읽힌다.
- 파일·레코드 순서를 고정해 같은 입력이면 같은 결과를 낸다 (AG-05).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from pyproj import CRS, Transformer

from .contours import _read_dbf_columns, _read_shx
from .crs import EPSG_5179
from .sources import sha256_file

LANDCOVER_DIR = "data/raw/_shared/me-landcover"
CODE_FIELDS = ("L3_CODE", "L2_CODE", "LC_CODE", "UCB", "CODE")
ALGORITHM = "me-landcover-l2-v1"

# 중분류(코드 앞 두 자리) → 지면 종류. 그리는 순서는 CLASS_ORDER.
CLASS_OF_L2 = {
    11: "urban", 13: "urban", 16: "urban",
    12: "industrial",
    14: "leisure",
    15: "paved",
    21: "paddy", 22: "field", 23: "greenhouse", 24: "orchard", 25: "crops",
    31: "forest_broadleaf", 32: "forest_conifer", 33: "forest_mixed",
    41: "grass_natural", 42: "grass_artificial",
    51: "wetland", 52: "wetland",
    61: "bare_natural", 62: "bare_artificial",
    71: "water", 72: "water",
}
CLASS_ORDER = (
    "urban", "industrial", "leisure", "paved",
    "paddy", "field", "greenhouse", "orchard", "crops",
    "forest_broadleaf", "forest_conifer", "forest_mixed",
    "grass_natural", "grass_artificial", "wetland",
    "bare_natural", "bare_artificial", "water",
)

_POLYGON_TYPES = (5, 15, 25)


def _dbf_field_names(path: Path) -> list[str]:
    with open(path, "rb") as f:
        head = f.read(32)
        hlen = struct.unpack_from("<H", head, 8)[0]
        raw = f.read(hlen - 32)
    names = []
    for i in range(0, len(raw) - 1, 32):
        if raw[i] == 0x0D:
            break
        names.append(raw[i:i + 11].split(b"\0")[0].decode("ascii", "replace").upper())
    return names


def _parse_codes(col: np.ndarray) -> np.ndarray:
    out = np.full(col.shape, -1, dtype=np.int64)
    for k, v in enumerate(col):
        s = v.strip().decode("ascii", "ignore")
        try:
            out[k] = int(float(s))
        except ValueError:
            pass
    return out


def _l2(code: int) -> int:
    return code // 10 if code >= 100 else code


def _record_polygon(buf: bytes):
    """SHP 다각형 레코드(머리 8바이트 제외) → shapely. 바깥 고리 합 - 구멍 고리 합."""
    stype = struct.unpack_from("<i", buf, 0)[0]
    if stype not in _POLYGON_TYPES:
        return None
    nparts, npts = struct.unpack_from("<2i", buf, 36)
    parts = np.frombuffer(buf, dtype="<i4", count=nparts, offset=44)
    pts = np.frombuffer(buf, dtype="<f8", count=npts * 2, offset=44 + 4 * nparts).reshape(-1, 2)
    bounds = list(parts) + [npts]
    outers, holes = [], []
    for a, b in zip(bounds[:-1], bounds[1:]):
        ring = pts[a:b]
        if len(ring) < 4:
            continue
        x, y = ring[:, 0], ring[:, 1]
        signed = float(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1]))
        poly = shapely.Polygon(ring)
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        (outers if signed < 0 else holes).append(poly)  # SHP: 바깥 고리 시계 방향
    if not outers:
        return None
    geom = shapely.union_all(outers)
    if holes:
        geom = geom.difference(shapely.union_all(holes))
    return None if geom.is_empty else geom


@dataclass
class _File:
    shp: Path
    crs: CRS
    to_src: Transformer
    to_5179: Transformer
    bbox: tuple[float, float, float, float]  # 원자료 좌표


@dataclass
class LandcoverLayer:
    """지면 종류 → 다각형(EPSG:5179) 과 보고용 기록."""

    classes: dict[str, object] = field(default_factory=dict)
    file_hashes: dict[str, str] = field(default_factory=dict)
    code_field: str | None = None
    polygons: int = 0
    unknown_codes: dict[int, int] = field(default_factory=dict)
    source: str = "me-landcover"
    counts: dict[str, int] = field(default_factory=dict)

    def report(self) -> dict:
        if self.source == "vworld":
            return {"algorithm": VWORLD_ALGORITHM, "source": "vworld", "nameFields": self.code_field,
                    "features": dict(sorted(self.counts.items()))}
        return {
            "algorithm": ALGORITHM,
            "source": "me-landcover",
            "files": len([k for k in self.file_hashes if k.endswith(".shp")]),
            "codeField": self.code_field,
            "polygons": self.polygons,
            "unknownCodes": {str(k): v for k, v in sorted(self.unknown_codes.items())},
        }


class LandcoverSource:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.files: list[_File] = []
        for shp in sorted(self.root.rglob("*.shp"), key=lambda p: p.relative_to(self.root).as_posix()):
            prj = shp.with_suffix(".prj")
            if not prj.exists() or not shp.with_suffix(".dbf").exists() or not shp.with_suffix(".shx").exists():
                raise FileNotFoundError(f"{shp.name}: .shx/.dbf/.prj 가 함께 있어야 합니다 (docs/data-acquisition.md).")
            crs = CRS.from_wkt(prj.read_text(encoding="ascii", errors="ignore"))
            with open(shp, "rb") as f:
                head = f.read(100)
            bbox = struct.unpack_from("<4d", head, 36)
            self.files.append(_File(
                shp=shp, crs=crs,
                to_src=Transformer.from_crs(EPSG_5179, crs, always_xy=True),
                to_5179=Transformer.from_crs(crs, EPSG_5179, always_xy=True),
                bbox=bbox,
            ))
        if not self.files:
            raise FileNotFoundError(f"{self.root} 에 토지피복지도 SHP 가 없습니다.")

    def read(self, extent5179: tuple[float, float, float, float]) -> LandcoverLayer:
        out = LandcoverLayer()
        parts: dict[str, list] = {}
        for f in self.files:
            sb = f.to_src.transform_bounds(*extent5179, densify_pts=21)
            fb = f.bbox
            if sb[0] > fb[2] or sb[2] < fb[0] or sb[1] > fb[3] or sb[3] < fb[1]:
                continue
            names = _dbf_field_names(f.shp.with_suffix(".dbf"))
            code_field = next((n for n in CODE_FIELDS if n in names), None)
            if code_field is None:
                raise ValueError(f"{f.shp.name}: 피복 코드 필드({', '.join(CODE_FIELDS)})가 없습니다. 필드: {names}")
            out.code_field = out.code_field or code_field
            codes = _parse_codes(_read_dbf_columns(f.shp.with_suffix(".dbf"), (code_field,))[code_field])
            offsets, lengths = _read_shx(f.shp.with_suffix(".shx"))
            if codes.size != offsets.size:
                raise ValueError(f"{f.shp.name}: SHP 레코드 {offsets.size}건과 DBF 레코드 {codes.size}건이 다릅니다")
            used = False
            with open(f.shp, "rb") as fh:
                for k in range(offsets.size):
                    fh.seek(int(offsets[k]) + 8)
                    buf = fh.read(int(lengths[k]) - 8)
                    if len(buf) < 44:
                        continue
                    rb = struct.unpack_from("<4d", buf, 4)
                    if sb[0] > rb[2] or sb[2] < rb[0] or sb[1] > rb[3] or sb[3] < rb[1]:
                        continue
                    cls = CLASS_OF_L2.get(_l2(int(codes[k])))
                    if cls is None:
                        out.unknown_codes[int(codes[k])] = out.unknown_codes.get(int(codes[k]), 0) + 1
                        continue
                    geom = _record_polygon(buf)
                    if geom is None:
                        continue
                    geom = shapely.transform(geom, lambda c, t=f.to_5179: np.column_stack(t.transform(c[:, 0], c[:, 1])))
                    parts.setdefault(cls, []).append(geom)
                    out.polygons += 1
                    used = True
            if used:
                for suffix in (".shp", ".shx", ".dbf", ".prj"):
                    p = f.shp.with_suffix(suffix)
                    out.file_hashes[f"me-landcover/{p.relative_to(self.root).as_posix()}"] = sha256_file(p)
        clip = shapely.box(*extent5179)
        for cls in CLASS_ORDER:
            if cls in parts:
                g = shapely.union_all(parts[cls]).intersection(clip)
                if not g.is_empty:
                    out.classes[cls] = g
        return out


# ── 브이월드 레이어로 대신하기 (ADR-0008 보완) ─────────────────────
# 토지피복지도가 없을 때 쓴다. 산림입지도(산림토양·경작지·과수원·전석지)와 주차면은 출처 면이다.
# 공원·녹지·광장은 조성된(집행완료·부분집행) 도시계획 시설 구역이며 실제 피복과 다를 수 있어 추정으로 남긴다.

VWORLD_ALGORITHM = "vworld-landcover-v2"
# 산림입지도 토양 이름 → 지면 종류. 표에 없는 이름(제지·주거지·기타 등)은 칠하지 않는다.
FOREST_SITE_CLASSES = (
    ("산림토양", "forest_mixed"),  # 갈색건조·약건·적윤, 적색계 — 임상 정보가 없어 혼효림 색
    ("약침식토양", "forest_mixed"), ("사방지토양", "forest_mixed"), ("미숙토양", "forest_mixed"),
    ("경작지", "field"), ("과수원", "orchard"), ("전석지", "bare_natural"),
)
FOREST_NAME_FIELDS = ("name", "toyang_nm")
# 도시계획 시설 대분류 → 지면 종류. 공공공지 등은 칠하지 않는다.
PARK_CLASSES = (("공원", "grass_artificial"), ("녹지", "grass_natural"), ("광장", "paved"), ("유원지", "leisure"))
PARK_CLASS_FIELDS = ("lcl_nam", "mls_nam", "dgm_nm")
PARK_BUILT = ("집행완료", "부분집행")  # 미집행·기타는 아직 조성되지 않았을 수 있다
PARK_STATE_FIELDS = ("exc_nam",)


def _first(props: dict, names: tuple[str, ...]) -> tuple[str | None, str]:
    for n in names:
        v = props.get(n)
        if isinstance(v, str) and v.strip():
            return n, v.strip()
    return None, ""


def landcover_from_vworld(layers: dict[str, list]) -> LandcoverLayer:
    """layers: 역할 → Feature 목록 (EPSG:5179). forest · parks · parking 역할을 지면 종류로 바꾼다.

    겹치면 주차면 > 산림입지도 > 공원·녹지·광장 순으로 앞의 것을 남긴다(공원 안 산지는 숲으로 보인다).
    """
    out = LandcoverLayer()
    counts: dict[str, int] = {}
    fields: set[str] = set()

    def bump(key: str) -> None:
        counts[key] = counts.get(key, 0) + 1

    def area_ok(f) -> bool:
        return f.geom.geom_type in ("Polygon", "MultiPolygon")

    parking_g = [f.geom for f in layers.get("parking", []) if area_ok(f)]
    counts["parking"] = len(parking_g)
    parking = shapely.union_all(parking_g) if parking_g else shapely.GeometryCollection()

    site: dict[str, list] = {}
    for f in layers.get("forest", []):
        key, name = _first(f.props, FOREST_NAME_FIELDS)
        cls = next((c for word, c in FOREST_SITE_CLASSES if word in name), None)
        bump(f"forest:{name or '이름 없음'}")
        if key:
            fields.add(key)
        if cls and area_ok(f):
            site.setdefault(cls, []).append(f.geom)

    parks: dict[str, list] = {}
    for f in layers.get("parks", []):
        key, name = _first(f.props, PARK_CLASS_FIELDS)
        skey, state = _first(f.props, PARK_STATE_FIELDS)
        cls = next((c for word, c in PARK_CLASSES if word in name), None)
        if cls and skey and state not in PARK_BUILT:
            bump(f"parks:{state}")
            continue
        bump(f"parks:{cls or '칠하지 않음'}")
        if key:
            fields.add(key)
        if cls and area_ok(f):
            parks.setdefault(cls, []).append(f.geom)

    taken = parking
    for group in (site, parks):
        for cls in CLASS_ORDER:
            if cls not in group:
                continue
            g = shapely.union_all(group[cls]).difference(taken)
            if g.is_empty:
                continue
            out.classes[cls] = shapely.union_all([out.classes[cls], g]) if cls in out.classes else g
            taken = shapely.union_all([taken, g])
    if not parking.is_empty:
        out.classes["paved"] = shapely.union_all([out.classes["paved"], parking]) if "paved" in out.classes             else parking
    out.polygons = sum(len(v) for v in layers.values() if v)
    out.source = "vworld"
    out.counts = counts
    out.code_field = ",".join(sorted(fields)) or None
    return out
