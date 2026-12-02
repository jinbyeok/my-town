"""지형 격자 메시 (PR-04, DT-01-1). 지표고는 표고 자료의 미터 단위 값을 그대로 쓴다.

정점은 EPSG:5179 절대 좌표의 step 배수 위치에만 놓인다(타일 격자가 전역 정렬). 그래서 이웃 타일·이웃
동의 같은 정점은 같은 표고를 갖는다. 법선은 한 칸 바깥까지 표고를 뽑아 중앙 차분으로 구하므로
타일 경계에서도 이웃과 같은 법선이 나온다.
"""

from __future__ import annotations

import numpy as np

from .gltf import Primitive


def grid_axis(lo: float, hi: float, step: float) -> np.ndarray:
    n = max(1, int(round((hi - lo) / step)))
    return np.linspace(lo, hi, n + 1)


def cell_centers(extent, step):
    minx, miny, maxx, maxy = extent
    xs = grid_axis(minx, maxx, step)
    ys = grid_axis(miny, maxy, step)
    cx, cy = np.meshgrid((xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2)
    return cx, cy  # (ny-1, nx-1), 행 = y 증가


def terrain_primitive(
    extent: tuple[float, float, float, float],
    step: float,
    sample_local,
    material: int,
    owned: np.ndarray | None = None,
    sample_pad=None,
) -> tuple[Primitive | None, dict]:
    """extent = 지역 좌표 (minx, miny, maxx, maxy). owned = 칸별 포함 여부 (ny-1, nx-1), None 이면 전부.

    sample_pad: 법선용 바깥 한 줄 표본 (값이 없으면 NaN 가능 → 가장자리 값으로 대신). 없으면 sample_local.
    """
    minx, miny, maxx, maxy = extent
    xs = grid_axis(minx, maxx, step)
    ys = grid_axis(miny, maxy, step)
    gx, gy = np.meshgrid(xs, ys)
    gz = sample_local(gx.ravel(), gy.ravel()).reshape(gx.shape)
    xp = np.concatenate([[xs[0] - step], xs, [xs[-1] + step]])
    yp = np.concatenate([[ys[0] - step], ys, [ys[-1] + step]])
    gxp, gyp = np.meshgrid(xp, yp)
    gzp = np.pad(gz, 1, mode="edge")
    ring = np.ones(gzp.shape, dtype=bool)
    ring[1:-1, 1:-1] = False
    pad_vals = (sample_pad or sample_local)(gxp[ring], gyp[ring])
    ok = np.isfinite(pad_vals)
    sub = gzp[ring]
    sub[ok] = pad_vals[ok]
    gzp[ring] = sub

    dzdx = (gzp[1:-1, 2:] - gzp[1:-1, :-2]) / (2 * step)
    dzdy = (gzp[2:, 1:-1] - gzp[:-2, 1:-1]) / (2 * step)
    normals = np.stack([-dzdx, -dzdy, np.ones_like(gz)], axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)

    ny, nx = gz.shape
    idx = np.arange(nx * ny).reshape(ny, nx)
    a = idx[:-1, :-1]
    b = idx[:-1, 1:]
    c = idx[1:, 1:]
    d = idx[1:, :-1]
    if owned is not None:
        keep = owned.astype(bool)
        a, b, c, d = a[keep], b[keep], c[keep], d[keep]
    else:
        a, b, c, d = a.ravel(), b.ravel(), c.ravel(), d.ravel()
    if a.size == 0:
        return None, {"zmin": np.inf, "zmax": -np.inf, "vertices": 0, "cells": 0}
    # 위에서 볼 때 반시계: (a, b, c), (a, c, d)
    tris = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1)

    used = np.unique(tris)
    remap = np.full(nx * ny, -1, dtype=np.int64)
    remap[used] = np.arange(used.size)
    positions = np.stack([gx, gy, gz], axis=-1).reshape(-1, 3)[used]
    uvs = np.stack([(gx - minx) / (maxx - minx), (maxy - gy) / (maxy - miny)], axis=-1).reshape(-1, 2)[used]

    prim = Primitive(
        positions=positions,
        normals=normals.reshape(-1, 3)[used],
        indices=remap[tris],
        material=material,
        uvs=uvs,
    )
    z = positions[:, 2]
    stats = {"zmin": float(z.min()), "zmax": float(z.max()), "vertices": int(used.size), "cells": int(a.size)}
    return prim, stats
