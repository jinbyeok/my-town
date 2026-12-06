"""지면 텍스처: 지표 피복·도로·수계·건물 바닥·공개 경계를 위에서 본 그림으로 그려 지형에 입힌다.

도로는 도로폭 전체를 길가(보도 등) 색으로 칠한 뒤, 차도를 아스팔트 색으로 덮는다 (ADR-0011).
차도 자료가 없으면 도로폭 전체가 차도다.

지형 메시는 성긴 격자여도 도로 가장자리가 선명하게 보인다. 색과 질감은 화면 표현일 뿐
자료 값이 아니므로 출처 구분 대상이 아니다. 지표 피복(ADR-0008)이 없으면 바탕은 한 가지 지면색이다.

질감 잡음은 난수가 아니라 EPSG:5179 절대 좌표의 정수 격자를 해시한 값 잡음이다. 같은 입력이면
같은 바이트이고(AG-05), 타일·동 경계에서도 이어진다.
"""

from __future__ import annotations

import io

import numpy as np
import shapely
from PIL import Image, ImageDraw

from .landcover import CLASS_ORDER

COLORS = {
    "outside": (226, 226, 220),
    "ground": (214, 222, 196),
    "water": (150, 196, 228),
    "road": (112, 113, 116),  # 아스팔트 차도
    "road_edge": (206, 204, 198),  # 차도 가장자리(연석)
    "roadside": (206, 198, 186),  # 도로폭 중 차도 밖 (보도·길어깨, 추정)
    "median": (176, 176, 168),  # 분리대 (추정)
    "unpaved": (192, 174, 142),  # 비포장 도로
    "sidewalk": (214, 206, 192),
    "footprint": (204, 198, 186),
    "boundary": (120, 120, 120),
}

# 지표 피복 종류별 색 (ADR-0008). 실제 계절·수종 색이 아니라 구분이 쉬운 차분한 대표색이다.
LANDCOVER_COLORS = {
    "urban": (222, 218, 208),
    "industrial": (212, 208, 202),
    "leisure": (200, 214, 170),
    "paved": (226, 224, 218),
    "paddy": (196, 210, 150),
    "field": (206, 196, 156),
    "greenhouse": (228, 230, 226),
    "orchard": (178, 196, 128),
    "crops": (196, 200, 150),
    "forest_broadleaf": (120, 150, 84),
    "forest_conifer": (84, 118, 72),
    "forest_mixed": (102, 134, 78),
    "grass_natural": (172, 194, 120),
    "grass_artificial": (156, 190, 108),
    "wetland": (150, 176, 150),
    "bare_natural": (204, 192, 164),
    "bare_artificial": (214, 198, 170),
    "water": COLORS["water"],
}

# 밝기 흔들림 폭 (±). 숲·초지·농지만 — 단색 면이 되지 않게 한다.
TEXTURE_AMPLITUDE = {
    "forest_broadleaf": 0.16, "forest_conifer": 0.16, "forest_mixed": 0.16,
    "grass_natural": 0.08, "grass_artificial": 0.05, "wetland": 0.06,
    "paddy": 0.04, "field": 0.05, "orchard": 0.08, "crops": 0.05, "bare_natural": 0.05,
}
NOISE_OCTAVES = ((8.0, 0.6), (32.0, 0.4))  # (격자 간격 m, 가중치)

SUPERSAMPLE = 2


def _rings(geom):
    if geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from _rings(g)


def _hash01(ix: np.ndarray, iy: np.ndarray) -> np.ndarray:
    """정수 격자점 → [0, 1) 값. 플랫폼과 무관한 정수 연산만 쓴다."""
    h = (ix.astype(np.int64) * 73856093) ^ (iy.astype(np.int64) * 19349663)
    h = (h ^ (h >> 13)) * 1274126177
    h = h ^ (h >> 16)
    return (h & 0xFFFF).astype(np.float64) / 65536.0


def value_noise(x: np.ndarray, y: np.ndarray, cell: float) -> np.ndarray:
    """절대 좌표 (x, y) 의 값 잡음, [0, 1). 격자 간격 cell m, 부드러운 쌍선형."""
    gx, gy = x / cell, y / cell
    ix, iy = np.floor(gx), np.floor(gy)
    fx, fy = gx - ix, gy - iy
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    ix, iy = ix.astype(np.int64), iy.astype(np.int64)
    v00, v10 = _hash01(ix, iy), _hash01(ix + 1, iy)
    v01, v11 = _hash01(ix, iy + 1), _hash01(ix + 1, iy + 1)
    return (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy


def noise_grid(cols: np.ndarray, rows: np.ndarray, cell: float) -> np.ndarray:
    """value_noise(*np.meshgrid(cols, rows), cell) 과 비트 단위로 같은 값을 (len(rows), len(cols)) 로 낸다.

    해시는 화소가 아니라 격자점마다 한 번, 가로 보간은 격자 줄마다 한 번만 계산한다. 화소마다 하는 연산의 순서와
    피연산자는 value_noise 와 같아서 결과가 같다(AG-05). 격자 하나가 화소 수십 개를 덮으므로 훨씬 빠르다.
    """
    gx, gy = cols / cell, rows / cell
    ix, iy = np.floor(gx), np.floor(gy)
    fx, fy = gx - ix, gy - iy
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    ix, iy = ix.astype(np.int64), iy.astype(np.int64)
    x0, y0 = int(ix.min()), int(iy.min())
    lattice = _hash01(np.arange(x0, int(ix.max()) + 2)[None, :], np.arange(y0, int(iy.max()) + 2)[:, None])
    cx, cy = ix - x0, iy - y0
    across = lattice[:, cx] * (1 - fx) + lattice[:, cx + 1] * fx  # (격자 줄, 화소 칸)
    fy = fy[:, None]
    return across[cy] * (1 - fy) + across[cy + 1] * fy


def render_ground(
    extent: tuple[float, float, float, float],
    size_px: int | tuple[int, int],
    layers: dict,
    origin: tuple[float, float] = (0.0, 0.0),
) -> bytes:
    """layers: landcover({종류: 도형}), water, roads(도로폭 전체), carriageway(차도, 없으면 roads 전체),
    median, unpaved, sidewalks, footprints (지역 좌표 shapely 도형), boundaries (동 경계선). origin: 지역 원점의 EPSG:5179 좌표 (질감 잡음을 절대 좌표에 맞춘다).

    어느 칸을 그릴지는 지형 메시가 정하므로(동 소유 칸만), 텍스처는 이웃 동과 같은 규칙으로 같은
    그림을 그린다 — 경계 칸에서도 이웃 동 텍스처와 이어진다.
    """
    minx, miny, maxx, maxy = extent
    w_px, h_px = (size_px, size_px) if isinstance(size_px, int) else size_px
    sw, sh = w_px * SUPERSAMPLE, h_px * SUPERSAMPLE
    sx = sw / (maxx - minx)
    sy = sh / (maxy - miny)
    tile_box = shapely.box(minx, miny, maxx, maxy)
    clip = tile_box.buffer(4)

    def px(coords):
        c = np.asarray(coords)
        return [(float(x), float(y)) for x, y in zip((c[:, 0] - minx) * sx, (maxy - c[:, 1]) * sy)]

    def mask_of(geom) -> Image.Image | None:
        """도형 → 1비트 마스크. 구멍은 비워 두어 아래에 칠한 색이 그대로 남는다."""
        geom = geom.intersection(clip)
        if geom.is_empty:
            return None
        m = Image.new("1", (sw, sh), 0)
        d = ImageDraw.Draw(m)
        drawn = False
        for poly in _rings(geom):
            d.polygon(px(poly.exterior.coords), fill=1)
            for hole in poly.interiors:
                d.polygon(px(hole.coords), fill=0)
            drawn = True
        return m if drawn else None

    # 1) 바탕: 지표 피복 종류 번호(0 = 피복 없음)
    landcover = layers.get("landcover") or {}
    kinds = Image.new("L", (sw, sh), 0)
    for idx, cls in enumerate(CLASS_ORDER, start=1):
        g = landcover.get(cls)
        if g is None:
            continue
        m = mask_of(g)
        if m is not None:
            kinds.paste(idx, mask=m)
    kind = np.asarray(kinds)
    lut = np.array([COLORS["ground"]] + [LANDCOVER_COLORS[c] for c in CLASS_ORDER], dtype=np.float64)
    amp_lut = np.array([0.0] + [TEXTURE_AMPLITUDE.get(c, 0.0) for c in CLASS_ORDER])
    m_per_px = (maxx - minx) / sw
    octaves = [(cell, w) for cell, w in NOISE_OCTAVES if cell >= 4 * m_per_px]
    wsum = sum(w for _, w in octaves)
    cols = minx + origin[0] + (np.arange(sw) + 0.5) / sx
    rgb = np.empty((sh, sw, 3), dtype=np.uint8)
    for r0 in range(0, sh, 256):  # 줄 묶음으로 나눠 메모리를 묶어 둔다
        r1 = min(sh, r0 + 256)
        k = kind[r0:r1]
        amp = amp_lut[k]
        if octaves and amp.any():
            rows = maxy + origin[1] - (np.arange(r0, r1) + 0.5) / sy
            n = sum(w * noise_grid(cols, rows, cell) for cell, w in octaves) / wsum
            c = lut[k] * (1.0 + amp * (n - 0.5) * 2.0)[..., None]
            rgb[r0:r1] = np.clip(np.rint(c), 0, 255).astype(np.uint8)
        else:
            rgb[r0:r1] = lut[k].astype(np.uint8)
    img = Image.fromarray(rgb, "RGB")

    # 2) 브이월드 지물 (정본): 길가 → 보도 → 차도 → 분리대·비포장 → 하천 → 건물 바닥
    def fill(geom, color):
        if geom is None or geom.is_empty:
            return
        m = mask_of(geom)
        if m is not None:
            img.paste(color, mask=m)

    roads = layers.get("roads")
    carriage = layers.get("carriageway")
    if carriage is None:
        carriage = roads
    fill(roads, COLORS["roadside"])
    fill(layers.get("sidewalks"), COLORS["sidewalk"])
    if carriage is not None and not carriage.is_empty:
        fill(carriage.buffer(0.3), COLORS["road_edge"])
        fill(carriage, COLORS["road"])
    fill(layers.get("median"), COLORS["median"])
    fill(layers.get("unpaved"), COLORS["unpaved"])
    fill(layers.get("water"), COLORS["water"])
    fill(layers.get("footprints"), COLORS["footprint"])

    draw = ImageDraw.Draw(img)
    lines = layers.get("boundaries")
    if lines is not None and not lines.is_empty:
        g = lines.intersection(clip)
        for part in getattr(g, "geoms", [g]):
            if part.geom_type == "LineString" and len(part.coords) > 1:
                draw.line(px(part.coords), fill=COLORS["boundary"], width=max(2, SUPERSAMPLE * 2))

    img = img.resize((w_px, h_px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
