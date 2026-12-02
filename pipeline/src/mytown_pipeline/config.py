"""지역 설정(regions/<id>/region.json) 읽기. 지역마다 다른 내용은 지침이 아니라 여기에 둔다 (AG-02)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class LayerSpec:
    id: str
    name: str
    role: str
    wfs: str | None = None  # 데이터 API에 없을 때 쓰는 WFS 레이어 이름


@dataclass(frozen=True)
class BuildParams:
    """제작 매개변수. 바꾸면 산출물이 바뀌므로 입력 해시에 포함된다."""

    tile_size_m: float = 512.0
    terrain_step_m: float = 8.0
    root_terrain_step_m: float = 32.0
    texture_m_per_px: float = 0.5
    root_texture_px: int = 2048  # 원경 텍스처 최대 크기
    root_texture_m_per_px: float = 4.0
    floor_height_m: float = 3.0
    default_road_width_m: float = 6.0
    default_stream_width_m: float = 12.0
    root_min_building_area_m2: float = 150.0
    # 원경(시 전체를 볼 때): 더 성긴 지형·작은 텍스처·큰 건물만, 건물 정보 없음
    far_terrain_step_m: float = 64.0
    far_texture_m_per_px: float = 8.0
    far_min_building_area_m2: float = 600.0
    far_simplify_m: float = 4.0


@dataclass(frozen=True)
class Region:
    id: str
    name: str
    parents: tuple[str, ...]
    parent_match: str
    code: str | None
    search_box: tuple[float, float, float, float]
    buffer_m: float
    layers: tuple[LayerSpec, ...]
    directory: Path
    params: BuildParams = field(default_factory=BuildParams)

    @property
    def config_text(self) -> str:
        return (self.directory / "region.json").read_text(encoding="utf-8")


def load_region(directory: str | Path) -> Region:
    directory = Path(directory)
    raw = json.loads((directory / "region.json").read_text(encoding="utf-8"))
    params = BuildParams(**raw.get("buildParams", {}))
    return Region(
        id=raw["id"],
        name=raw["name"],
        parents=tuple(raw["parents"]),
        parent_match=raw["parentMatch"],
        code=raw.get("code"),
        search_box=tuple(raw["searchBox4326"]),
        buffer_m=float(raw["bufferMeters"]),
        layers=tuple(LayerSpec(**layer) for layer in raw["vworldLayers"]),
        directory=directory,
        params=params,
    )
