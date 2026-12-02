"""도로·수계 면.

1차 기본 제작에서는 도로 중심선과 도로폭으로 도로 면을 추정한다(실폭도로 자료 연결 전).
하천망은 선이므로 폭 속성이 없으면 기본 폭으로 추정한다. 둘 다 보고서에 추정으로 남긴다.
"""

from __future__ import annotations

import shapely

from .sources import Feature, FieldPick

ROAD_WIDTH = ("road_bt", "roadbt", "rd_wid", "road_wd", "rdwd", "rvwd", "width", "wdth")
STREAM_WIDTH = ("rvr_wid", "width", "wid")


class SurfaceBuilder:
    def __init__(self, default_width: float, width_fields: tuple[str, ...]):
        self.default_width = default_width
        self.pick = FieldPick(width_fields)
        self.counts = {"lines": 0, "polygons": 0, "width_source": 0, "width_default": 0}

    def build(self, features: list[Feature], to_local):
        parts = []
        for f in features:
            g = to_local(f.geom)
            if g.geom_type in ("Polygon", "MultiPolygon"):
                parts.append(g)
                self.counts["polygons"] += 1
                continue
            try:
                w = float(self.pick.get(f.props))
            except (TypeError, ValueError):
                w = 0.0
            if w > 0:
                self.counts["width_source"] += 1
            else:
                w = self.default_width
                self.counts["width_default"] += 1
            self.counts["lines"] += 1
            parts.append(g.buffer(w / 2.0, quad_segs=4, join_style="round"))
        if not parts:
            return shapely.GeometryCollection()
        return shapely.union_all(parts).buffer(0)

    def report(self) -> dict:
        return {"widthField": self.pick.chosen, "defaultWidthM": self.default_width, **self.counts}


def union_polygons(features: list[Feature], to_local):
    """정밀 자료의 면(차도구간·보도구간)을 합친다. 출처 값이므로 추정이 아니다."""
    polys = [to_local(f.geom) for f in features if f.geom.geom_type in ("Polygon", "MultiPolygon")]
    if not polys:
        return shapely.GeometryCollection()
    return shapely.union_all(polys).buffer(0)
