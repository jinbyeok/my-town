"""좌표계 변환 (DR-01).

정본 좌표: EPSG:5179 (UTM-K, GRS80) 평면 미터 + 정표고(원자료 DEM의 수직 기준).
지역 좌표: 지역 원점 기준 미터. x=동, y=북, z=정표고.
"""

from __future__ import annotations

import numpy as np
import shapely
from pyproj import CRS, Transformer

EPSG_5179 = "EPSG:5179"
HORIZONTAL = "EPSG:5179 (UTM-K, GRS80)"
VERTICAL = "원자료 DEM의 정표고 (인천만 평균해수면 기준으로 가정, 자료 대장에서 확인)"

_TO_5179 = Transformer.from_crs("EPSG:4326", EPSG_5179, always_xy=True)
_TO_4326 = Transformer.from_crs(EPSG_5179, "EPSG:4326", always_xy=True)


def lonlat_to_5179(lon, lat):
    return _TO_5179.transform(lon, lat)


def xy5179_to_lonlat(x, y):
    return _TO_4326.transform(x, y)


_CACHE: dict[str, Transformer] = {"EPSG:4326": _TO_5179}


def geom_to_5179(geom, src_crs: str = "EPSG:4326"):
    tr = _CACHE.get(src_crs)
    if tr is None:
        tr = _CACHE[src_crs] = Transformer.from_crs(src_crs, EPSG_5179, always_xy=True)

    def fn(coords: np.ndarray) -> np.ndarray:
        x, y = tr.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, fn)


def geom_4326_to_5179(geom):
    return geom_to_5179(geom, "EPSG:4326")


def transformer_from_5179(crs_wkt_or_epsg) -> Transformer:
    return Transformer.from_crs(EPSG_5179, CRS.from_user_input(crs_wkt_or_epsg), always_xy=True)


def to_local(geom, origin: tuple[float, float]):
    ox, oy = origin
    return shapely.transform(geom, lambda c: c - np.array([ox, oy]))
