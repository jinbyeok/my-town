"""원자료 채택 전 조사 (DR-07): 판본·공간 범위·좌표계·단위·갱신 주기·결측률·이용 조건."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import rasterio

from .config import Region
from .registers import load_sources
from .sources import sha256_file


def _attr_missing(features: list[dict]) -> dict[str, float]:
    keys = sorted({k for f in features for k in (f.get("properties") or {})})
    out = {}
    n = max(len(features), 1)
    for k in keys:
        missing = sum(1 for f in features if (f.get("properties") or {}).get(k) in (None, "", " "))
        out[k] = round(missing / n, 4)
    return out


def survey_region(repo_root: Path, raw_root: Path, region: Region) -> dict:
    reg = load_sources(repo_root)
    raw_dir = region.raw_dir(raw_root)
    result = {"region": region.id, "items": []}
    vdir = raw_dir / "vworld"
    manifest = json.loads((vdir / "manifest.json").read_text(encoding="utf-8")) if (vdir / "manifest.json").exists() else None
    if manifest:
        src = reg.get("vworld-2d", {})
        for entry in manifest.get("files", []):
            path = vdir / entry["name"]
            if not path.exists() or not entry["name"].endswith(".geojson"):
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            feats = data.get("features", [])
            xs, ys = [], []
            for f in feats:
                c = np.asarray(_flatten(f["geometry"]["coordinates"])) if f.get("geometry") else None
                if c is not None and c.size:
                    xs.extend(c[:, 0])
                    ys.extend(c[:, 1])
            result["items"].append({
                "source": "vworld-2d",
                "layer": entry.get("layer"),
                "edition": {"fetchedAt": manifest.get("fetchedAt"), "sha256": sha256_file(path)},
                "extent4326": [min(xs), min(ys), max(xs), max(ys)] if xs else None,
                "crs": "EPSG:4326 (요청 좌표계)",
                "units": "도(degree) → 제작 시 EPSG:5179 미터",
                "updateCycle": src.get("updateCycle", "확인 필요"),
                "features": len(feats),
                "geometryTypes": sorted({f["geometry"]["type"] for f in feats if f.get("geometry")}),
                "attributeMissingRate": _attr_missing(feats),
                "license": src.get("license", "확인 필요"),
                "licenseStatus": src.get("licenseStatus", "확인 필요"),
            })
        if manifest.get("errors"):
            result["fetchErrors"] = manifest["errors"]
    dem_dir = raw_dir / "ngii-dem"
    src = reg.get("ngii-dem", {})
    for p in sorted(dem_dir.rglob("*")) if dem_dir.exists() else []:
        if p.suffix.lower() not in (".tif", ".tiff", ".img", ".asc", ".bil", ".dem"):
            continue
        with rasterio.open(p) as ds:
            arr = ds.read(1, masked=True)
            result["items"].append({
                "source": "ngii-dem",
                "file": p.name,
                "edition": {"sha256": sha256_file(p)},
                "extent": list(ds.bounds),
                "crs": ds.crs.to_string() if ds.crs else "없음",
                "units": "m (수평), 표고 m (수직 기준 확인 필요)",
                "resolution": [abs(ds.transform.a), abs(ds.transform.e)],
                "size": [ds.width, ds.height],
                "updateCycle": src.get("updateCycle", "확인 필요"),
                "missingRate": round(float(np.ma.getmaskarray(arr).mean()), 4),
                "valueRange": [float(arr.min()), float(arr.max())] if arr.count() else None,
                "license": src.get("license", "확인 필요"),
                "licenseStatus": src.get("licenseStatus", "확인 필요"),
            })
    lc_dir = raw_root / "_shared" / "me-landcover"
    if lc_dir.exists():
        result["items"].extend(_survey_landcover(lc_dir, reg.get("me-landcover", {})))
    return result


def _survey_landcover(lc_dir: Path, src: dict) -> list[dict]:
    """토지피복지도 SHP (ADR-0008): 파일별 좌표계·범위·레코드 수·코드 필드·코드 분포."""
    import struct

    from pyproj import CRS

    from .contours import _read_dbf_columns
    from .landcover import CLASS_OF_L2, CODE_FIELDS, _dbf_field_names, _l2, _parse_codes

    items = []
    for shp in sorted(lc_dir.rglob("*.shp"), key=lambda p: p.relative_to(lc_dir).as_posix()):
        prj, dbf = shp.with_suffix(".prj"), shp.with_suffix(".dbf")
        crs = CRS.from_wkt(prj.read_text(encoding="ascii", errors="ignore")) if prj.exists() else None
        with open(shp, "rb") as f:
            bbox = list(struct.unpack_from("<4d", f.read(100), 36))
        names = _dbf_field_names(dbf) if dbf.exists() else []
        field = next((n for n in CODE_FIELDS if n in names), None)
        codes = _parse_codes(_read_dbf_columns(dbf, (field,))[field]) if field else np.array([], dtype=np.int64)
        values, counts = np.unique(codes, return_counts=True)
        items.append({
            "source": "me-landcover",
            "file": shp.relative_to(lc_dir).as_posix(),
            "edition": {"sha256": sha256_file(shp)},
            "extent": bbox,
            "crs": crs.to_string() if crs else "없음 (.prj 필요)",
            "units": "m",
            "fields": names,
            "codeField": field,
            "features": int(codes.size),
            "codeCounts": {str(int(v)): int(c) for v, c in zip(values, counts)},
            "unmappedRate": round(float(np.mean([_l2(int(c)) not in CLASS_OF_L2 for c in codes])), 4) if codes.size else None,
            "updateCycle": src.get("updateCycle", "확인 필요"),
            "license": src.get("license", "확인 필요"),
            "licenseStatus": src.get("licenseStatus", "확인 필요"),
        })
    return items


def _flatten(coords):
    if coords and isinstance(coords[0], (int, float)):
        return [coords[:2]]
    out = []
    for c in coords:
        out.extend(_flatten(c))
    return out
