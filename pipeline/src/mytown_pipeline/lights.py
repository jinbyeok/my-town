"""가로등·보안등 (ADR-0016): 재난안전데이터 공유플랫폼 공통POI 위치 → 좌표 검사 → 등주·등기구 모형과 밤 불빛 자리.

원자료는 전국 한 벌이다(data/raw/_shared/safetydata/<자료>/pages/*.json.gz, tools/fetch-safetydata.mjs).
제작 전에 한 번 EPSG:5179 4,096 m 칸으로 나눈 색인(data/cache/safetydata)을 만들고, 동마다 필요한 칸만 읽는다.
동 빌드의 입력 해시에는 읽은 칸 파일만 들어가므로, 먼 지역 자료가 바뀌어도 이 동을 다시 만들지 않는다.

- 좌표계는 값 범위로 판별한다(경위도·EPSG:3857·EPSG:5179). 판별하지 못하면 멈춘다.
- 좌표 검사(제작 지침 2절): 동 안 점의 도로중심선까지 거리 중앙값과 건물 안에 찍힌 비율. 기준을 넘으면 그 동에는
  그 자료의 등을 하나도 놓지 않는다(CN-05). 통과해도 건물 안에 찍힌 점은 놓지 않는다.
- 높이·팔 길이·등기구 크기는 규격 일반값으로 가정한다. 팔은 가장 가까운 도로 면 쪽으로 뻗는다(추정).
- 밤 불빛은 등 아래 지면에 그린 원판(빛이 닿는 자리)이다. 켜고 끄는 시각은 웹앱이 정한다(일몰 15분 전 ~ 일출 15분 뒤).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer

from .config import BuildParams
from .crs import EPSG_5179
from .facilities import GRAY, UP, _Mesh, heading_deg
from .gltf import Primitive
from .sources import FieldPick, sha256_file

SHARED_DIR = "data/raw/_shared/safetydata"
CACHE_DIR = "safetydata"
SOURCE_ID = "mois-safetydata-poi"
INDEX_ALGORITHM = "safetydata-cells-v1"
CELL_M = 4096.0
FLUSH_PAGES = 100  # 이만큼 쪽을 읽을 때마다 칸별 임시 파일에 덧붙인다 (전국 자료를 메모리에 다 들지 않게)


@dataclass(frozen=True)
class LightKind:
    dataset: str  # 받은 자료 폴더 이름
    kind: str  # FacilityKind
    name: str
    api: str  # 기본 API 번호 (실제로 쓴 번호는 manifest)


KINDS = (
    LightKind("streetlights", "streetLight", "가로등", "DSSP-IF-00084"),
    LightKind("securitylights", "securityLight", "보안등", "DSSP-IF-00083"),
)

# 원자료 항목 이름 후보 (소문자). 공개된 사용 예의 이름(SN, XMAP_CRTS, YMAP_CRTS, ROAD_NM_ADDR, FCLT_TYPE)이 먼저다.
ID_FIELDS = ("sn", "fclt_mng_no", "mng_no", "id")
X_FIELDS = ("xmap_crts", "lot", "lo", "longitude", "경도")
Y_FIELDS = ("ymap_crts", "lat", "la", "latitude", "위도")
ADDR_FIELDS = ("road_nm_addr", "rdnmadr", "addr", "lnmadr")
TYPE_FIELDS = ("fclt_type",)

# 대한민국 범위로 본 좌표계 판별 (좌표계, x 범위, y 범위)
CRS_RANGES = (
    ("EPSG:4326", (124.0, 132.0), (33.0, 39.0)),
    ("EPSG:3857", (13.8e6, 14.7e6), (3.89e6, 4.73e6)),
    ("EPSG:5179", (0.7e6, 1.4e6), (1.4e6, 2.1e6)),
)
KOREA_5179 = (0.7e6, 1.4e6, 1.4e6, 2.1e6)


def detect_crs(xs, ys) -> tuple[str, bool]:
    """값 범위(중앙값)로 좌표계를 판별한다. 반환: (좌표계, x·y 순서가 바뀌었는지). 판별하지 못하면 ValueError."""
    xs, ys = np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)
    if xs.size == 0:
        raise ValueError("좌표가 있는 행이 없어 좌표계를 판별할 수 없습니다")
    x, y = float(np.median(xs)), float(np.median(ys))
    for crs, (x0, x1), (y0, y1) in CRS_RANGES:
        if x0 <= x <= x1 and y0 <= y <= y1:
            return crs, False
        if x0 <= y <= x1 and y0 <= x <= y1:
            return crs, True
    raise ValueError(f"좌표계를 판별하지 못했습니다 (좌표 중앙값 x={x:.3f}, y={y:.3f}). 자료 대장에 좌표계를 확인해 적어 주세요")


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


def _records(gz_bytes: bytes) -> list[dict]:
    body = json.loads(gzip.decompress(gz_bytes).decode("utf-8")).get("body")
    if isinstance(body, dict):
        items = body.get("items")
        body = items.get("item") if isinstance(items, dict) else items
    return [{str(k).lower(): v for k, v in r.items()} for r in (body or []) if isinstance(r, dict)]


@dataclass
class LampRecord:
    id: str
    kind: LightKind
    x: float  # EPSG:5179
    y: float
    address: str | None
    ftype: str | None
    api: str


class LightIndex:
    """받은 전국 자료 하나(가로등 또는 보안등)의 칸 색인."""

    def __init__(self, kind: LightKind, raw_dir: Path, cache_dir: Path):
        self.kind = kind
        self.raw_dir = raw_dir
        self.cache_dir = cache_dir
        self.cells_dir = cache_dir / "cells"
        self.meta_path = cache_dir / "_index.json"

    @property
    def manifest_path(self) -> Path:
        return self.raw_dir / "manifest.json"

    def manifest(self) -> dict | None:
        p = self.manifest_path
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def status(self) -> str:
        """missing(안 받음) · incomplete(받는 중) · stale(색인 필요) · ready"""
        m = self.manifest()
        if m is None:
            return "missing"
        if not m.get("complete"):
            return "incomplete"
        meta = self.meta()
        if meta is None or meta.get("algorithm") != INDEX_ALGORITHM or meta.get("manifestSha256") != sha256_file(self.manifest_path):
            return "stale"
        return "ready"

    def meta(self) -> dict | None:
        return json.loads(self.meta_path.read_text(encoding="utf-8")) if self.meta_path.exists() else None

    def ensure(self, log=None) -> dict | None:
        """색인이 오래됐으면 만든다. 쓸 수 있는 색인의 정보(없으면 None)."""
        st = self.status()
        if st in ("missing", "incomplete"):
            return None
        if st == "stale":
            self.build(log)
        return self.meta()

    def build(self, log=None) -> dict:
        manifest = self.manifest()
        if not manifest or not manifest.get("complete"):
            raise ValueError(f"{self.raw_dir}: 다 받은 자료가 아닙니다 (tools/fetch-safetydata.mjs)")
        files = sorted(manifest["files"], key=lambda f: f["name"])
        if log:
            log(f"{self.kind.name} 색인 만들기: {len(files)}쪽")
        # 1) 좌표계: 앞쪽 몇 쪽의 값 범위로 판별
        picks = {"id": FieldPick(ID_FIELDS), "x": FieldPick(X_FIELDS), "y": FieldPick(Y_FIELDS),
                 "address": FieldPick(ADDR_FIELDS), "type": FieldPick(TYPE_FIELDS)}
        sx, sy = [], []
        for f in files[:5]:
            for r in _records((self.raw_dir / f["name"]).read_bytes()):
                x, y = _num(picks["x"].get(r)), _num(picks["y"].get(r))
                if not (math.isnan(x) or math.isnan(y)):
                    sx.append(x)
                    sy.append(y)
        if picks["x"].chosen is None or picks["y"].chosen is None:
            raise ValueError(f"{self.kind.name}: 좌표 항목을 찾지 못했습니다. 받은 항목: {manifest.get('fields')}")
        crs, swapped = detect_crs(sx, sy)
        tr = None if crs == EPSG_5179 else Transformer.from_crs(crs, EPSG_5179, always_xy=True)
        # 2) 쪽 순서대로 읽어 칸별 임시 파일에 덧붙인다
        tmp = self.cache_dir / "cells.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        counts = Counter()
        seen: set[str] = set()
        buffers: dict[str, list[str]] = defaultdict(list)

        def flush():
            for name in sorted(buffers):
                with open(tmp / f"{name}.jsonl", "a", encoding="utf-8", newline="\n") as fh:
                    fh.write("\n".join(buffers[name]) + "\n")
            buffers.clear()

        for n, f in enumerate(files, 1):
            data = (self.raw_dir / f["name"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != f["sha256"]:
                raise ValueError(f"{f['name']}: 해시가 manifest 와 다릅니다. 다시 받아 주세요 (--restart)")
            rows, xs, ys = [], [], []
            for r in _records(data):
                counts["read"] += 1
                rid = _text(picks["id"].get(r))
                if rid is None:
                    rid = "h" + hashlib.sha256(json.dumps(r, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                    counts["noId"] += 1
                if rid in seen:
                    counts["duplicateId"] += 1
                    continue
                seen.add(rid)
                x, y = _num(picks["x"].get(r)), _num(picks["y"].get(r))
                if math.isnan(x) or math.isnan(y):
                    counts["noCoordinates"] += 1
                    continue
                if swapped:
                    x, y = y, x
                rows.append((rid, _text(picks["address"].get(r)), _text(picks["type"].get(r))))
                xs.append(x)
                ys.append(y)
            if rows:
                ax, ay = np.asarray(xs), np.asarray(ys)
                if tr is not None:
                    # 한 점이면 스칼라로 (pyproj 가 길이 1 배열을 점 하나로 다루며 NumPy 경고를 낸다)
                    ax, ay = (tr.transform(ax, ay) if ax.size > 1 else
                              tuple(np.array([v]) for v in tr.transform(float(ax[0]), float(ay[0]))))
                    ax, ay = np.asarray(ax, dtype=np.float64), np.asarray(ay, dtype=np.float64)
                for (rid, addr, ftype), x, y in zip(rows, ax.tolist(), ay.tolist()):
                    if not (KOREA_5179[0] <= x <= KOREA_5179[1] and KOREA_5179[2] <= y <= KOREA_5179[3]):
                        counts["outOfKorea"] += 1
                        continue
                    cell = f"{math.floor(x / CELL_M)}_{math.floor(y / CELL_M)}"
                    buffers[cell].append(json.dumps([rid, round(x, 2), round(y, 2), addr, ftype], ensure_ascii=False))
                    counts["indexed"] += 1
            if n % FLUSH_PAGES == 0:
                flush()
                if log:
                    log(f"  {n}/{len(files)}쪽")
        flush()
        # 3) 칸마다 번호순으로 정리 (같은 입력이면 같은 바이트, AG-05)
        cells = 0
        for p in sorted(tmp.glob("*.jsonl")):
            recs = sorted((json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line),
                          key=lambda r: r[0])
            (tmp / f"{p.stem}.json").write_text(
                json.dumps({"records": recs}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
            p.unlink()
            cells += 1
        shutil.rmtree(self.cells_dir, ignore_errors=True)
        os.replace(tmp, self.cells_dir)
        meta = {
            "algorithm": INDEX_ALGORITHM,
            "dataset": self.kind.dataset,
            "api": manifest.get("api"),
            "manifestSha256": sha256_file(self.manifest_path),
            "fetched": [manifest.get("firstFetchedOn"), manifest.get("lastFetchedOn")],
            "settings": {
                "crs": crs,
                "crsBasis": "좌표 값 범위(중앙값)로 판별",
                "swappedXY": swapped,
                "fieldsUsed": {k: p.chosen for k, p in picks.items()},
                "cellSizeM": CELL_M,
            },
            "counts": dict(sorted(counts.items())),
            "cells": cells,
        }
        self.meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if log:
            log(f"  {self.kind.name}: {counts['indexed']:,}개를 칸 {cells}개로 ({crs}{', x·y 바뀜' if swapped else ''})")
        return meta

    def read(self, bounds) -> tuple[list[LampRecord], dict[str, str]]:
        """EPSG:5179 범위 (minx, miny, maxx, maxy) 안의 점과, 읽은 파일 해시(입력 해시용)."""
        meta = self.meta()
        if meta is None:
            return [], {}
        settings = json.dumps(meta["settings"], ensure_ascii=False, sort_keys=True).encode()
        hashes = {f"safetydata/{self.kind.dataset}/settings": hashlib.sha256(settings).hexdigest()}
        out = []
        minx, miny, maxx, maxy = bounds
        for i in range(math.floor(minx / CELL_M), math.floor(maxx / CELL_M) + 1):
            for j in range(math.floor(miny / CELL_M), math.floor(maxy / CELL_M) + 1):
                p = self.cells_dir / f"{i}_{j}.json"
                if not p.exists():
                    continue
                hashes[f"safetydata/{self.kind.dataset}/cells/{p.name}"] = sha256_file(p)
                for rid, x, y, addr, ftype in json.loads(p.read_text(encoding="utf-8"))["records"]:
                    if minx <= x <= maxx and miny <= y <= maxy:
                        out.append(LampRecord(rid, self.kind, x, y, addr, ftype, meta.get("api") or self.kind.api))
        return sorted(out, key=lambda r: r.id), hashes


class LightSource:
    """가로등·보안등 색인 묶음. 받은 자료가 없으면 아무 것도 하지 않는다."""

    def __init__(self, raw_dir: Path, cache_dir: Path):
        self.indexes = [LightIndex(k, raw_dir / k.dataset, cache_dir / k.dataset) for k in KINDS]

    @classmethod
    def from_repo(cls, root: Path, cache: str = "data/cache") -> "LightSource":
        return cls(root / SHARED_DIR, root / cache / CACHE_DIR)

    def ensure(self, log=None) -> dict[str, str]:
        """색인이 필요하면 만든다. 자료별 상태."""
        out = {}
        for ix in self.indexes:
            ix.ensure(log)
            out[ix.kind.dataset] = ix.status()
        return out

    def read(self, bounds) -> tuple[dict[str, list[LampRecord]], dict[str, str], dict[str, str]]:
        """(자료별 점, 파일 해시, 자료별 상태). 색인이 준비된 자료만 읽는다."""
        lamps, hashes, status = {}, {}, {}
        for ix in self.indexes:
            st = ix.status()
            status[ix.kind.dataset] = st
            if st == "ready":
                recs, h = ix.read(bounds)
                lamps[ix.kind.dataset] = recs
                hashes.update(h)
        return lamps, hashes, status

    def report(self) -> dict:
        out = {}
        for ix in self.indexes:
            meta = ix.meta() if ix.status() == "ready" else None
            out[ix.kind.dataset] = {"status": ix.status(), **({
                "api": meta.get("api"), "fetched": meta.get("fetched"), **meta["settings"]} if meta else {})}
        return out


# ── 동 안의 등: 좌표 검사·방향·모형 ─────────────────────────

HOUSING_COLOR = (70, 74, 78, 255)
LENS_COLOR = (255, 238, 205, 255)
POOL_RGB = (255, 196, 128)
POOL_RINGS = ((0.0, 210), (0.35, 150), (0.7, 60), (1.0, 0))  # (반지름 비율, 불투명도) — 가운데가 밝고 가장자리는 0
POOL_SEGMENTS = 16
POOL_LIFT_M = 0.08  # 노면표시(0.04 m)보다 조금 위
POLE_R = {"streetLight": 0.11, "securityLight": 0.08}
HOUSING = {"streetLight": (0.75, 0.32, 0.16), "securityLight": (0.45, 0.22, 0.12)}  # (팔 방향, 옆, 높이) m


@dataclass
class Lamp:
    id: str
    kind: LightKind
    xy: np.ndarray  # 지역 좌표
    address: str | None
    ftype: str | None
    api: str
    height: float = 0.0
    arm: float = 0.0
    pool: float = 0.0
    facing: np.ndarray = field(default_factory=lambda: np.array([0.0, 1.0]))
    heading_basis: str = "missing"
    heading_note: str = ""

    @property
    def source(self) -> str:
        return f"{SOURCE_ID}:{self.api}"

    @property
    def lamp_xy(self) -> np.ndarray:
        """등기구(팔 끝) 위치."""
        return self.xy + self.facing * self.arm


def _unit(v) -> np.ndarray:
    n = math.hypot(float(v[0]), float(v[1]))
    return np.asarray(v, dtype=np.float64) / n if n > 1e-9 else np.array([0.0, 1.0])


class StreetLights:
    """동 안의 가로등·보안등. read() 뒤 lamps 는 (종류, 번호) 순."""

    def __init__(self, params: BuildParams):
        self.P = params
        self.counts: Counter = Counter()
        self.checks: dict[str, dict] = {}
        self.lamps: list[Lamp] = []

    def _dims(self, kind: str) -> tuple[float, float, float]:
        P = self.P
        if kind == "streetLight":
            return P.streetlight_height_m, P.streetlight_arm_m, P.streetlight_pool_m
        return P.securitylight_height_m, P.securitylight_arm_m, P.securitylight_pool_m

    def read(self, records: dict[str, list[LampRecord]], origin, owned, centerlines, footprints, roads,
             directions) -> "StreetLights":
        """records: 자료별 점(EPSG:5179). owned(x, y) → 이 동 소유 여부 배열. centerlines: 도로중심선(지역 좌표) 목록.
        footprints·roads: 건물 바닥·도로 면 (지역 좌표). directions: RoadDirections."""
        P = self.P
        ox, oy = origin
        lines = [c for c in centerlines if c is not None and not c.is_empty]
        network = shapely.MultiLineString([g for c in lines for g in getattr(c, "geoms", [c])]) if lines else None
        if footprints is not None and not footprints.is_empty:
            shapely.prepare(footprints)
        road_area = roads if roads is not None and not roads.is_empty else None
        if road_area is not None:
            shapely.prepare(road_area)
        placed: dict[str, list[Lamp]] = {}
        for k in KINDS:
            recs = records.get(k.dataset)
            if recs is None:
                continue
            x = np.array([r.x - ox for r in recs], dtype=np.float64)
            y = np.array([r.y - oy for r in recs], dtype=np.float64)
            mine = owned(x, y) if len(recs) else np.zeros(0, dtype=bool)
            recs = [r for r, m in zip(recs, mine) if m]
            x, y = x[mine], y[mine]
            check = self._check(k, x, y, network, footprints)
            self.checks[k.dataset] = check
            if not check["passed"]:
                self.counts[f"{k.kind}:rejectedByCheck"] += len(recs)
                continue
            inside = check.pop("_inside")
            keep = []
            for r, xi, yi, ins in zip(recs, x, y, inside):
                if ins:
                    self.counts[f"{k.kind}:insideBuilding"] += 1
                    continue
                keep.append(Lamp(r.id, k, np.array([xi, yi]), r.address, r.ftype, r.api))
            placed[k.kind] = self._merge(keep, P.light_merge_m, f"{k.kind}:mergedSamePlace")
        # 보안등이 가로등과 같은 자리(같은 등을 두 자료가 함께 실은 것으로 보임)면 가로등만 둔다
        if placed.get("streetLight") and placed.get("securityLight"):
            tree = shapely.STRtree(shapely.points([l.xy for l in placed["streetLight"]]))
            kept = []
            for lamp in placed["securityLight"]:
                if len(tree.query(shapely.Point(*lamp.xy), predicate="dwithin", distance=P.light_cross_duplicate_m)):
                    self.counts["securityLight:sameAsStreetLight"] += 1
                else:
                    kept.append(lamp)
            placed["securityLight"] = kept
        for kind in ("streetLight", "securityLight"):
            for lamp in placed.get(kind, []):
                lamp.height, lamp.arm, lamp.pool = self._dims(kind)
                self._face(lamp, road_area, directions)
                self.counts[f"{kind}:placed"] += 1
                self.counts[f"{kind}:heading:{lamp.heading_basis}"] += 1
                self.lamps.append(lamp)
        return self

    def _check(self, k: LightKind, x, y, network, footprints) -> dict:
        """좌표 정확도 검사 (제작 지침 2절): 도로중심선까지 거리, 건물 안에 찍힌 비율."""
        P = self.P
        n = int(x.size)
        out = {"points": n, "maxInsideBuildingRatio": P.light_max_inside_building_ratio,
               "maxMedianCenterlineM": P.light_max_median_centerline_m}
        if n == 0:
            return {**out, "passed": True, "note": "이 동 안에 점 없음", "_inside": np.zeros(0, dtype=bool)}
        inside = (shapely.contains_xy(footprints, x, y) if footprints is not None and not footprints.is_empty
                  else np.zeros(n, dtype=bool))
        ratio = float(inside.mean())
        out["insideBuildingRatio"] = round(ratio, 4)
        if network is None:
            return {**out, "passed": False, "reason": "도로중심선이 없어 거리를 잴 수 없음"}
        dist = shapely.distance(shapely.points(np.column_stack([x, y])), network)
        med = float(np.median(dist))
        out.update(centerlineM={"p10": round(float(np.percentile(dist, 10)), 2), "median": round(med, 2),
                                "p90": round(float(np.percentile(dist, 90)), 2)})
        # 주소를 좌표로 바꾼 자료는 여러 점이 같은 자리(건물 대표점)에 몰린다 — 판정에는 쓰지 않고 기록만
        _, uniq = np.unique(np.round(np.column_stack([x, y]), 1), axis=0, return_counts=True)
        out["sharedPositionRatio"] = round(float(uniq[uniq > 1].sum()) / n, 4)
        reasons = []
        if ratio > P.light_max_inside_building_ratio:
            reasons.append(f"건물 안에 찍힌 점 {ratio:.0%} > {P.light_max_inside_building_ratio:.0%}")
        if med > P.light_max_median_centerline_m:
            reasons.append(f"도로중심선까지 거리 중앙값 {med:.1f} m > {P.light_max_median_centerline_m:g} m")
        if reasons:
            return {**out, "passed": False, "reason": "; ".join(reasons)}
        return {**out, "passed": True, "_inside": inside}

    def _merge(self, lamps: list[Lamp], radius: float, counter: str) -> list[Lamp]:
        """같은 종류가 radius 안에 겹치면 번호가 앞인 하나만 (같은 등주를 두 번 실은 것으로 봄)."""
        kept: list[Lamp] = []
        grid: dict[tuple[int, int], list[Lamp]] = defaultdict(list)
        for lamp in sorted(lamps, key=lambda l: l.id):
            ci, cj = math.floor(lamp.xy[0] / radius), math.floor(lamp.xy[1] / radius)
            near = [o for di in (-1, 0, 1) for dj in (-1, 0, 1) for o in grid.get((ci + di, cj + dj), [])]
            if any(math.hypot(*(o.xy - lamp.xy)) <= radius for o in near):
                self.counts[counter] += 1
                continue
            grid[(ci, cj)].append(lamp)
            kept.append(lamp)
        return kept

    def _face(self, lamp: Lamp, road_area, directions) -> None:
        """팔 방향: 가장 가까운 도로 면 쪽 (추정). 도로 면 안이면(중앙분리대 등) 어느 쪽인지 몰라 도로와 직각으로."""
        P = self.P
        pt = shapely.Point(*lamp.xy)
        if road_area is not None and not shapely.contains_xy(road_area, *lamp.xy):
            line = shapely.shortest_line(pt, road_area)
            d = float(line.length)
            if 1e-3 < d <= P.light_road_max_m:
                (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
                lamp.facing = _unit([bx - ax, by - ay])
                lamp.heading_basis = "estimated"
                lamp.heading_note = f"가장 가까운 도로 면 쪽 ({d:.1f} m)"
                return
        d = directions.at(*lamp.xy) if directions is not None else None
        if d is not None:
            lamp.facing = np.array([-d[1], d[0]])
            lamp.heading_note = ("도로 면 안에 있어 팔이 어느 쪽인지 모름 — 도로와 직각으로 그림"
                                 if road_area is not None and shapely.contains_xy(road_area, *lamp.xy)
                                 else f"{P.light_road_max_m:g} m 안에 도로 면이 없음 — 가까운 도로와 직각으로 그림")
        else:
            lamp.heading_note = "가까운 도로를 찾지 못함 — 북쪽으로 그림"
        lamp.heading_basis = "missing"

    def info(self, lamp: Lamp) -> dict:
        src = lamp.source
        name = lamp.kind.name
        heading = heading_deg(lamp.facing) if lamp.heading_basis != "missing" else None
        return {
            "id": lamp.id,
            "kind": lamp.kind.kind,
            "name": {"value": name, "basis": "source", "source": src},
            "detail": ({"value": f"원자료 시설 유형: {lamp.ftype}", "basis": "source", "source": src} if lamp.ftype else
                       {"value": None, "basis": "missing", "note": "원자료에 시설 유형이 없음"}),
            "heightM": {"value": lamp.height, "basis": "estimated", "source": src,
                        "note": f"원자료에 높이가 없어 {name} 일반 높이 {lamp.height:g} m를 가정 (팔 {lamp.arm:g} m)"},
            "headingDeg": {"value": heading, "basis": lamp.heading_basis, "note": lamp.heading_note},
            "postId": {"value": None, "basis": "missing", "note": f"{name}은 자기 등주에 달려 있음 — 따로 지주 자료가 없음"},
            "address": ({"value": lamp.address, "basis": "source", "source": src} if lamp.address else
                        {"value": None, "basis": "missing", "note": "원자료에 주소가 없음"}),
        }

    def report(self) -> dict:
        P = self.P
        return {
            "checks": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in sorted(self.checks.items())},
            "counts": dict(sorted(self.counts.items())),
            "assumed": {
                "streetLight": {"heightM": P.streetlight_height_m, "armM": P.streetlight_arm_m, "poolRadiusM": P.streetlight_pool_m},
                "securityLight": {"heightM": P.securitylight_height_m, "armM": P.securitylight_arm_m,
                                  "poolRadiusM": P.securitylight_pool_m},
                "mergeM": P.light_merge_m, "crossDuplicateM": P.light_cross_duplicate_m, "roadMaxM": P.light_road_max_m,
            },
            "schedule": "웹앱이 일몰 15분 전에 켜고 일출 15분 뒤에 끔 (ADR-0016)",
        }


def lamp_assembly(mesh: _Mesh, lens: _Mesh, lamp: Lamp, fid: int, ground) -> float:
    """등주·팔·등기구를 mesh 에, 아래를 보는 발광면을 lens 에 더하고 가장 높은 z 를 돌려준다. ground(x, y) → 지면 높이."""
    g = float(ground(*lamp.xy))
    top = g + lamp.height
    f = np.array([lamp.facing[0], lamp.facing[1], 0.0])
    side = np.cross(UP, f)
    end = lamp.lamp_xy
    mesh.pole(lamp.xy, g - 0.3, top + 0.06, POLE_R[lamp.kind.kind], GRAY, fid)
    mesh.box([*(lamp.xy + lamp.facing * lamp.arm / 2), top], f, side, UP, (lamp.arm, 0.07, 0.07), GRAY, fid)
    hl, hw, hh = HOUSING[lamp.kind.kind]
    hz = top + 0.035 - hh / 2
    mesh.box([*end, hz], f, side, UP, (hl, hw, hh), HOUSING_COLOR, fid)
    lens.box([*end, hz - hh / 2 - 0.01], f, side, UP, (hl * 0.8, hw * 0.75, 0.02), LENS_COLOR, 0)
    return top + 0.1


def lens_primitive(lens: _Mesh, material: int) -> Primitive | None:
    """발광면: 고를 수 없는 장식 메시 (feature ID 없음)."""
    if not lens.pos:
        return None
    return Primitive(positions=np.vstack(lens.pos), normals=np.vstack(lens.nor), indices=np.concatenate(lens.idx),
                     material=material, colors=np.vstack(lens.col).astype(np.uint8))


def pools_primitive(lamps: list[Lamp], ground_many, material: int) -> Primitive | None:
    """등 아래 지면의 빛 원판들. 지형 메시와 같은 삼각형으로 정점 높이를 맞춘다. ground_many(x, y) → z 배열."""
    if not lamps:
        return None
    ang = np.arange(POOL_SEGMENTS) * 2 * math.pi / POOL_SEGMENTS
    ring_xy = np.column_stack([np.cos(ang), np.sin(ang)])
    unit_xy = [np.zeros((1, 2))] + [ring_xy * r for r, _ in POOL_RINGS[1:]]
    unit = np.vstack(unit_xy)
    alpha = np.concatenate([[POOL_RINGS[0][1]]] + [np.full(POOL_SEGMENTS, a) for _, a in POOL_RINGS[1:]])
    tris = []
    s = POOL_SEGMENTS
    for k in range(s):  # 가운데 부채꼴
        tris += [0, 1 + k, 1 + (k + 1) % s]
    for ring in range(len(POOL_RINGS) - 2):  # 고리
        a0, b0 = 1 + ring * s, 1 + (ring + 1) * s
        for k in range(s):
            k1 = (k + 1) % s
            tris += [a0 + k, b0 + k, b0 + k1, a0 + k, b0 + k1, a0 + k1]
    tris = np.asarray(tris, dtype=np.uint32)
    nv = unit.shape[0]
    xy = np.vstack([lamp.lamp_xy + unit * lamp.pool for lamp in lamps])
    z = np.asarray(ground_many(xy[:, 0], xy[:, 1]), dtype=np.float64) + POOL_LIFT_M
    colors = np.tile(np.array([*POOL_RGB, 0], dtype=np.uint8), (xy.shape[0], 1))
    colors[:, 3] = np.tile(alpha, len(lamps)).astype(np.uint8)
    return Primitive(positions=np.column_stack([xy, z]), normals=np.tile(UP, (xy.shape[0], 1)),
                     indices=np.concatenate([tris + i * nv for i in range(len(lamps))]),
                     material=material, colors=colors)
