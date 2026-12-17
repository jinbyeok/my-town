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
    # 중간 단계 (ADR-0012): 동 원경과 근경 사이에 근경 2×2(1 km)·4×4(2 km) 묶음을 둬서, 기준 위치 가까이만 근경을 받는다.
    # 항목 순서 = 근경에 가까운 단계부터. 단계 오차(geometricError) = 지면 그림 m/px × lod_error_per_m_per_px
    # (기존 원경 루트 4 m/px → 24와 같은 비율).
    mid_terrain_steps_m: tuple[float, ...] = (16.0, 32.0)
    mid_texture_m_per_px: tuple[float, ...] = (1.0, 2.0)
    mid_min_building_area_m2: tuple[float, ...] = (0.0, 60.0)
    mid_simplify_m: tuple[float, ...] = (0.5, 1.0)
    lod_error_per_m_per_px: float = 6.0
    # 도로 노면 추정 (ADR-0011). 규격의 일반값으로 가정한 값이며, 쓴 값은 보고서에 남는다.
    lane_width_m: float = 3.0  # 차로 폭 — 3차로 이하 도로
    arterial_lane_width_m: float = 3.25  # 차로 폭 — 4차로 이상이거나 분리대가 있는 도로
    arterial_min_lanes: int = 4
    median_width_m: float = 2.0  # 분리대 폭 (원자료에 없음)
    centerline_min_carriageway_m: float = 6.0  # 차도가 이보다 좁으면 중앙선을 긋지 않는다
    marking_line_width_m: float = 0.15
    double_line_gap_m: float = 0.15  # 중앙선 복선 사이 간격
    lane_dash_m: float = 3.0  # 차선 점선: 칠한 길이
    lane_gap_m: float = 5.0  # 차선 점선: 빈 길이
    junction_margin_m: float = 2.0  # 교차로에서 만나는 도로의 가장자리(도로폭/2)보다 더 비우는 거리
    marking_lift_m: float = 0.04  # 지형 메시 위로 띄우는 높이 (겹침 깜빡임 방지)
    # 도로면을 펴서 지형 메시에 끼워 넣기 (ADR-0033). 표고 자료와 격자 간격은 그대로다 (ADR-0018·0032). False 는 견줄 때만
    roadbed: bool = True
    roadbed_min_width_m: float = 3.0  # 이보다 좁은 길과 비포장 길은 지형에 칠하기만 한다
    roadbed_shoulder_m: float = 0.5  # 도로폭 바깥으로 더 펴는 폭
    roadbed_smooth_m: float = 16.0  # 종단 높이를 고르는 창의 절반 길이
    roadbed_bridge_max_m: float = 80.0  # 이 길이 안에서 꺼졌다 올라오는 곳은 다리로 보고 양 끝 높이로 잇는다
    roadbed_mid_steps: int = 1  # 도로면을 끼워 넣을 중간 단계 수 (근경에 가까운 단계부터)
    roadbed_mid_min_lanes: int = 2  # 중간 단계에서는 이 차로 수 이상 도로만
    # 정밀도로지도 노면 (ADR-0013). 위치는 출처 도형, 아래 값은 규격의 일반값으로 가정한 값이며 보고서에 남는다.
    stop_line_width_m: float = 0.45  # 정지선 폭
    crosswalk_stripe_m: float = 0.5  # 횡단보도 줄무늬 폭
    crosswalk_gap_m: float = 0.5  # 횡단보도 줄무늬 사이
    speed_bump_height_m: float = 0.10  # 과속방지턱 높이 (원호형)
    speed_bump_band_m: float = 0.5  # 과속방지턱 황색·백색 사선 띠 폭
    speed_bump_slice_m: float = 0.25  # 과속방지턱 높이를 싣는 간격 (진행 방향)
    source_marking_cover_m: float = 4.0  # 출처 차선에서 이 거리 안은 추정 차선을 긋지 않는다
    road_direction_max_m: float = 30.0  # 횡단보도·방지턱 방향을 정할 (정사각형에 가까운 면만) 도로중심선을 찾는 거리
    shape_axis_min_ratio: float = 1.3  # 면의 긴 변/짧은 변이 이 이상이면 짧은 변을 진행 방향으로 본다
    # 도로 시설물 (ADR-0014). 위치·높이는 정밀도로지도, 아래 값은 높이를 잴 수 없을 때와 모형 치수의 가정값이다.
    signal_arm_min_m: float = 1.5  # 지주에서 이보다 멀리 떨어진 신호등은 팔(가로대)에 매단 것으로 본다
    signal_height_overhead_m: float = 5.6  # 높이를 잴 수 없는 팔 매단 신호등 (성남시 원자료 중앙값)
    signal_height_post_m: float = 2.9  # 높이를 잴 수 없는 지주 부착 신호등 (성남시 원자료 중앙값)
    signal_crosswalk_max_m: float = 25.0  # 보행 신호등은 이 거리 안의 가장 가까운 횡단보도를 바라본다
    # 가로등·보안등 (ADR-0016). 위치는 재난안전데이터 공통POI, 아래 값은 원자료에 없어 규격 일반값으로 가정한 값이다.
    streetlight_height_m: float = 10.0  # 가로등 등기구 높이
    streetlight_arm_m: float = 1.8  # 가로등 팔 길이
    streetlight_pool_m: float = 18.0  # 밤에 빛이 닿는 지면 원의 반지름 (밝기 곡선은 웹앱이 이 안에서 계산, 1.8 × 높이)
    securitylight_height_m: float = 6.0
    securitylight_arm_m: float = 0.9
    securitylight_pool_m: float = 10.0
    light_max_inside_building_ratio: float = 0.1  # 좌표 검사: 건물 안에 찍힌 점이 이보다 많으면 그 동에 놓지 않는다
    light_max_median_centerline_m: float = 15.0  # 좌표 검사: 도로중심선까지 거리 중앙값이 이보다 멀면 놓지 않는다
    light_road_max_m: float = 30.0  # 팔은 이 거리 안의 가장 가까운 차도 면 쪽으로 뻗는다
    light_merge_m: float = 0.5  # 같은 종류 점이 이 거리 안에 겹치면 하나만
    # 같은 등을 여러 대장(시설관서명이 관리번호·주소 이름·빈 값인 묶음)이 함께 실은 것: 서로 다른 대장의 점이 서로 가장
    # 가까운 짝이고 이 거리 안이면 하나로 본다 (분당구는 짝 거리 3~7 m, 같은 대장 안 등 간격은 20~25 m)
    light_inventory_merge_m: float = 10.0
    light_cross_duplicate_m: float = 1.5  # 보안등이 가로등과 이 거리 안이면 같은 등으로 보고 가로등만
    # 버스 정류소 (ADR-0020). 위치·이름은 경기버스정보 정류소 조회, 아래 값은 원자료에 없어 가정한 값이다.
    # 지주형 정류소 표지 높이(표지판 윗변). 쉘터 유무는 자료가 없어 표지만 세운다. 지도에서 알아보기 쉽게 일반값(2.7 m)보다
    # 조금 높게 잡는다 (2026-12-09, 표지판도 0.9 m로 키움 — busstops.py)
    busstop_sign_height_m: float = 3.0
    # 좌표 검사: 건물 안쪽 깊이(가장자리에서 busstop_building_edge_m 넘게) 찍힌 점이 이보다 많으면 그 동에 놓지 않는다
    busstop_max_inside_building_ratio: float = 0.1
    # 건물 윤곽 가장자리에서 이 거리 안쪽까지는 '가장자리에 걸린 점'으로 보고 동 단위 판정에 넣지 않는다 (놓지도 않는다).
    # 구시가지 5개 동의 건물 안 36곳이 모두 가장자리에서 2.4 m 안(중앙값 0.6 m) — 건물에 붙은 길가 정류소였다
    busstop_building_edge_m: float = 3.0
    # 좌표 검사: 도로중심선까지 거리 중앙값이 이보다 멀면 놓지 않는다. 버스는 넓은 도로를 다녀 길가 정류소가 중심선에서
    # 멀다 (구미동 92곳: 중앙값 14.4 m, 90% 19.9 m) — 가로등 기준(15 m)보다 넓게 잡는다
    busstop_max_median_centerline_m: float = 25.0
    busstop_road_max_m: float = 30.0  # 표지는 이 거리 안의 가장 가까운 차도 면 쪽을 본다

    def __post_init__(self):
        # region.json 의 목록 값을 튜플로 (고정 dataclass 라 값이 바뀌지 않게)
        for name, value in list(vars(self).items()):
            if isinstance(value, list):
                object.__setattr__(self, name, tuple(value))
        n = len(self.mid_terrain_steps_m)
        if not (len(self.mid_texture_m_per_px) == len(self.mid_min_building_area_m2) == len(self.mid_simplify_m) == n):
            raise ValueError("중간 단계 매개변수(mid_*)는 개수가 같아야 합니다")
        res = [self.texture_m_per_px, *self.mid_texture_m_per_px, self.root_texture_m_per_px, self.far_texture_m_per_px]
        if any(a >= b for a, b in zip(res, res[1:])):
            raise ValueError(f"지면 그림 m/px 는 근경 < 중간 단계 < 원경 루트 < 최원경 순으로 커져야 합니다: {res}")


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

    def raw_dir(self, raw_root: Path) -> Path:
        """이 동의 원자료 폴더: <raw_root>/<시도>/<시군구>/<구>/<읍면동> — region.json 의 parents·name 그대로 (ADR-0025)."""
        return Path(raw_root).joinpath(*(raw_part(p, self.id) for p in (*self.parents, self.name)))


# 원자료 폴더 이름으로 쓸 수 없는 글자 (Windows 파일 이름 금지 문자 포함)
_BAD_PART_CHARS = set('/\\:*?"<>|')


def raw_part(value: str, region_id: str) -> str:
    """행정구역 이름 하나를 원자료 폴더 이름으로. '_' 로 시작하는 이름은 공용 폴더(_shared·_batch) 몫이라 쓰지 않는다."""
    s = str(value)
    if not s or s != s.strip() or s in (".", "..") or s.startswith("_") or _BAD_PART_CHARS & set(s):
        raise ValueError(f"{region_id}: 원자료 폴더 이름으로 쓸 수 없는 행정구역 이름입니다: {value!r}")
    return s


def find_raw(raw_root: Path, kind: str) -> list[tuple[str, Path]]:
    """받은 동마다 (지역 ID, <동 폴더>/<kind>) — 지역 ID 순. kind 는 'vworld'·'building-register' 같은 자료 폴더.

    동 폴더는 깊이와 상관없이 <kind>/manifest.json 이 있는 곳이다. 지역 ID 는 그 manifest 의 region(없으면 동 폴더 이름)이라
    폴더를 어디에 두든 입력 해시·색인 열쇠가 같다. 맨 위의 '_' 폴더(_shared·_batch)는 동 폴더가 아니다.
    """
    out: list[tuple[str, Path]] = []
    if not raw_root.exists():
        return out
    for top in sorted(p for p in raw_root.iterdir() if p.is_dir() and not p.name.startswith("_")):
        for mp in top.rglob(f"{kind}/manifest.json"):
            rid = json.loads(mp.read_text(encoding="utf-8")).get("region") or mp.parent.parent.name
            out.append((str(rid), mp.parent))
    out.sort(key=lambda e: (e[0], e[1].as_posix()))
    dup = sorted({rid for (rid, _), (nxt, _) in zip(out, out[1:]) if rid == nxt})
    if dup:
        where = ", ".join(d.relative_to(raw_root).as_posix() for rid, d in out if rid in dup)
        raise ValueError(f"같은 지역의 원자료({kind})가 여러 곳에 있습니다: {where}. 하나만 남겨 주세요.")
    return out


def load_region(directory: str | Path) -> Region:
    directory = Path(directory)
    raw = json.loads((directory / "region.json").read_text(encoding="utf-8"))
    params = BuildParams(**raw.get("buildParams", {}))
    for part in (*raw["parents"], raw["name"]):
        raw_part(part, raw["id"])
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
