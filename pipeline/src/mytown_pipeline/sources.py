"""원자료 읽기: 브이월드 GeoJSON, 국토지리정보원 DEM.

원자료의 속성 이름은 자료마다 다르므로 후보 이름 목록으로 찾고,
실제로 쓴 필드를 기록해 제작 결과 보고에 남긴다 (DR-07, PR-09).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import rasterio
import shapely

from .crs import geom_to_5179, transformer_from_5179


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Feature:
    geom: object  # shapely geometry, EPSG:5179
    props: dict


@dataclass
class FieldPick:
    """후보 이름 중 실제로 값이 있는 필드를 고르고, 무엇을 골랐는지 기억한다."""

    candidates: tuple[str, ...]
    chosen: str | None = None

    def get(self, props: dict):
        if self.chosen is None:
            for name in self.candidates:
                if name in props:
                    self.chosen = name
                    break
        if self.chosen is None:
            return None
        value = props.get(self.chosen)
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
            if value == "" or value.lower() in {"null", "none"}:
                return None
        return value


def read_geojson_5179(path: Path, src_crs: str = "EPSG:4326") -> list[Feature]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: list[Feature] = []
    for f in data.get("features", []):
        if not f.get("geometry"):
            continue
        geom = shapely.geometry.shape(f["geometry"])
        if geom.is_empty:
            continue
        # 점의 높이값(정밀도로지도 신호등·지주 등)은 평면 변환에서 버려지므로 따로 남긴다 (ADR-0014)
        z = geom.z if geom.geom_type == "Point" and geom.has_z else None
        geom = geom_to_5179(geom, src_crs)
        if not geom.is_valid:
            geom = shapely.make_valid(geom)
        props = {str(k).lower(): v for k, v in (f.get("properties") or {}).items()}
        if z is not None and np.isfinite(z):
            props["_z"] = float(z)
        out.append(Feature(geom=geom, props=props))
    return out


@dataclass
class RawRegionData:
    directory: Path
    manifest: dict
    boundary: Feature
    layers: dict[str, list[Feature]] = field(default_factory=dict)  # role -> features
    layer_ids: dict[str, str] = field(default_factory=dict)  # role -> layer id
    file_hashes: dict[str, str] = field(default_factory=dict)


def load_vworld(raw_dir: Path) -> RawRegionData:
    vdir = raw_dir / "vworld"
    manifest_path = vdir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"{manifest_path} 가 없습니다. 사용자 PC에서 tools/fetch-vworld.mjs 를 먼저 실행해 주세요 "
            "(docs/data-acquisition.md)."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    crs_of = {e["name"]: e.get("crs", "EPSG:4326") for e in manifest.get("files", [])}
    boundary = read_geojson_5179(vdir / "boundary.geojson", crs_of.get("boundary.geojson", "EPSG:4326"))
    if len(boundary) != 1:
        raise ValueError(f"경계 피처가 1개가 아닙니다: {len(boundary)}")
    data = RawRegionData(directory=raw_dir, manifest=manifest, boundary=boundary[0])
    for entry in sorted(manifest.get("files", []), key=lambda e: e["name"]):
        path = vdir / entry["name"]
        if not path.exists():
            continue
        data.file_hashes[f"vworld/{entry['name']}"] = sha256_file(path)
        role = entry.get("role")
        if role in (None, "boundary", "catalog"):
            continue
        data.layers[role] = read_geojson_5179(path, crs_of.get(entry["name"], "EPSG:4326"))
        data.layer_ids[role] = entry.get("layer", entry["name"])
    return data


class Dem:
    """DEM 래스터를 EPSG:5179 좌표로 쌍선형 표본 추출한다. 여러 파일이면 앞의 파일이 우선."""

    SUFFIXES = (".tif", ".tiff", ".img", ".asc", ".bil", ".dem")

    def __init__(self, paths: list[Path]):
        if not paths:
            raise FileNotFoundError("DEM 파일이 없습니다.")
        self.paths = sorted(paths)
        self.layers = []
        self.crs_names = []
        self.resolutions = []
        for p in self.paths:
            with rasterio.open(p) as ds:
                if ds.crs is None:
                    raise ValueError(f"{p.name}: 좌표계 정보가 없습니다. 자료 대장에 좌표계를 적고 지역 설정에 지정해야 합니다.")
                arr = ds.read(1, masked=True).astype("float64").filled(np.nan)
                self.layers.append((arr, ds.transform, transformer_from_5179(ds.crs)))
                self.crs_names.append(ds.crs.to_string())
                self.resolutions.append((abs(ds.transform.a), abs(ds.transform.e)))

    @classmethod
    def from_directory(cls, directory: Path) -> "Dem":
        paths = [p for p in directory.rglob("*") if p.suffix.lower() in cls.SUFFIXES]
        return cls(paths)

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        out = np.full(x.shape, np.nan)
        for arr, transform, tr in self.layers:
            todo = np.isnan(out)
            if not todo.any():
                break
            sx, sy = tr.transform(x[todo], y[todo])
            inv = ~transform
            sx, sy = np.asarray(sx), np.asarray(sy)
            col = inv.a * sx + inv.b * sy + inv.c - 0.5
            row = inv.d * sx + inv.e * sy + inv.f - 0.5
            h, w = arr.shape
            c0 = np.floor(col).astype(int)
            r0 = np.floor(row).astype(int)
            fc = col - c0
            fr = row - r0
            valid = (c0 >= 0) & (r0 >= 0) & (c0 + 1 < w) & (r0 + 1 < h)
            vals = np.full(col.shape, np.nan)
            if valid.any():
                cc, rr, fcv, frv = c0[valid], r0[valid], fc[valid], fr[valid]
                v00 = arr[rr, cc]
                v01 = arr[rr, cc + 1]
                v10 = arr[rr + 1, cc]
                v11 = arr[rr + 1, cc + 1]
                vals[valid] = (
                    v00 * (1 - fcv) * (1 - frv)
                    + v01 * fcv * (1 - frv)
                    + v10 * (1 - fcv) * frv
                    + v11 * fcv * frv
                )
            sub = out[todo]
            sub[np.isnan(sub)] = vals[np.isnan(sub)]
            out[todo] = sub
        return out

    def describe(self) -> dict:
        return {
            "files": [p.name for p in self.paths],
            "crs": sorted(set(self.crs_names)),
            "resolution_m": sorted({round(min(r), 3) for r in self.resolutions}),
        }


def fill_nan(values: np.ndarray) -> tuple[np.ndarray, int]:
    """결측 표고를 유효값의 중앙값으로 채우고 결측 개수를 돌려준다(보고서에 기록)."""
    missing = int(np.isnan(values).sum())
    if missing == 0:
        return values, 0
    valid = values[~np.isnan(values)]
    fill = float(np.median(valid)) if valid.size else 0.0
    out = values.copy()
    out[np.isnan(out)] = fill
    return out, missing
