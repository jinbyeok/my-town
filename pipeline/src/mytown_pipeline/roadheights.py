"""정밀도로지도 일반도로 높이 → 지형 고정점 (ADR-0017).

원자료: 동마다 브이월드 2D 데이터 API로 받은 정밀도로지도 주행경로링크(A2 `LT_L_A2LINK`, 차로 가운데 3차원 선).
높이값은 등고선과 같은 정표고다(성남시 일반도로에서 등고선 지형과의 차 중앙값 −0.8 m, 타원체고라면 +25 m 안팎).
도로 유형(roadtype) 1(일반 도로)만 쓴다. 2 터널·3 교량·4 지하차도·5 고가는 지면 높이가 아니므로 뺀다(뜻은 ADR-0015).

- 표고 블록(contours.py)은 어느 동을 만들든 같은 값이어야 하므로(ADR-0006) 동마다 받은 파일을 모두 모아 색인 하나로
  만든다. 같은 링크 ID는 동 ID 순서로 앞의 것 하나만 쓴다.
- 선을 2 m 간격으로 촘촘히 찍은 점(x, y, z, EPSG:5179)을 2,048 m 칸 파일(`<cache>/cells/<i>_<j>.npy`)로 나눈다.
- 색인은 원자료 파일 내용(sha256)이 바뀌면 다시 만든다. 표고 블록 열쇠에는 그 블록이 읽은 점의 내용 해시를 넣는다(AG-05).
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from pyproj import Transformer

from .contours import _densify
from .crs import EPSG_5179
from .sources import sha256_file
from .underground import _code

ALGORITHM = "hd-road-heights-v1"
LAYER_ROLE = "laneLinks"  # 지역 설정·manifest 의 역할 이름 (LT_L_A2LINK)
SOURCE = "vworld-2d:LT_L_A2LINK"
ROAD_TYPES = ("1",)  # 일반 도로만 지면으로 본다
CELL_M = 2048
DENSIFY_M = 2.0


def _lines(geom: dict) -> list[list]:
    t = geom.get("type")
    if t == "LineString":
        return [geom["coordinates"]]
    if t == "MultiLineString":
        return list(geom["coordinates"])
    return []


class RoadHeights:
    """전국(받은 동 전체) 정밀도로지도 일반도로 높이 점. points(bbox) 는 EPSG:5179 (N, 3) 배열."""

    def __init__(self, raw_root: Path, cache_dir: Path):
        self.raw_root = raw_root
        self.cache_dir = cache_dir
        self._meta: dict | None = None
        self._cells: dict[tuple[int, int], np.ndarray] = {}

    @property
    def settings(self) -> dict:
        return {"algorithm": ALGORITHM, "source": SOURCE, "roadTypes": list(ROAD_TYPES), "cellM": CELL_M,
                "densifyM": DENSIFY_M}

    def files(self) -> list[tuple[str, Path, str]]:
        """(동 ID, 파일, 좌표계) — 동 ID 순. manifest 에 링크 역할로 적힌 파일만."""
        out = []
        if not self.raw_root.exists():
            return out
        for d in sorted(p for p in self.raw_root.iterdir() if p.is_dir()):
            mp = d / "vworld" / "manifest.json"
            if not mp.exists():
                continue
            manifest = json.loads(mp.read_text(encoding="utf-8"))
            for e in sorted(manifest.get("files", []), key=lambda e: e["name"]):
                path = d / "vworld" / e["name"]
                if e.get("role") == LAYER_ROLE and path.exists():
                    out.append((d.name, path, e.get("crs", "EPSG:4326")))
        return out

    def _wanted(self) -> dict:
        return {**self.settings, "files": [[rid, p.name, crs, sha256_file(p)] for rid, p, crs in self.files()]}

    def _index_path(self) -> Path:
        return self.cache_dir / "_index.json"

    def ensure(self, log=None) -> dict:
        """색인이 원자료와 맞지 않으면 다시 만든다. 여러 작업 프로세스가 읽기 전에 주 프로세스가 부른다."""
        wanted = self._wanted()
        ip = self._index_path()
        if ip.exists():
            meta = json.loads(ip.read_text(encoding="utf-8"))
            if meta.get("source") == wanted:
                self._meta = meta
                return meta
        if log:
            log(f"정밀도로지도 도로 높이 색인 만들기: 링크 파일 {len(wanted['files'])}개")
        self._meta = self._build(wanted)
        self._cells = {}
        return self._meta

    def _build(self, wanted: dict) -> dict:
        seen: set[str] = set()
        cells: dict[tuple[int, int], list[np.ndarray]] = defaultdict(list)
        counts: Counter = Counter()
        for rid, path, crs in self.files():
            tr = Transformer.from_crs(crs, EPSG_5179, always_xy=True)
            data = json.loads(path.read_text(encoding="utf-8"))
            for f in data.get("features", []):
                props = {str(k).lower(): v for k, v in (f.get("properties") or {}).items()}
                fid = str(props.get("id") or "").strip()
                if not fid:
                    counts["noId"] += 1
                    continue
                if fid in seen:
                    counts["duplicate"] += 1
                    continue
                seen.add(fid)
                rt = _code(props.get("roadtype"))
                if rt not in ROAD_TYPES:
                    counts[f"excludedRoadtype{rt or '?'}"] += 1
                    continue
                used = False
                for line in _lines(f.get("geometry") or {}):
                    c = np.asarray(line, dtype=np.float64)
                    if c.ndim != 2 or c.shape[0] < 2 or c.shape[1] < 3:
                        counts["noZ"] += 1
                        continue
                    x, y = tr.transform(c[:, 0], c[:, 1])
                    p = _densify(np.column_stack([x, y, c[:, 2]]), DENSIFY_M)
                    p = p[np.isfinite(p).all(axis=1)]
                    if not len(p):
                        continue
                    used = True
                    ci = np.floor(p[:, 0] / CELL_M).astype(np.int64)
                    cj = np.floor(p[:, 1] / CELL_M).astype(np.int64)
                    for i, j in sorted(set(zip(ci.tolist(), cj.tolist()))):
                        cells[(i, j)].append(p[(ci == i) & (cj == j)])
                counts["links" if used else "noGeometry"] += 1
        tmp = self.cache_dir / "cells.tmp"
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        index = {}
        for (i, j) in sorted(cells):
            arr = np.vstack(cells[(i, j)]).astype("<f8")
            np.save(tmp / f"{i}_{j}.npy", arr)
            index[f"{i}_{j}"] = int(len(arr))
        final = self.cache_dir / "cells"
        if final.exists():
            shutil.rmtree(final)
        tmp.rename(final)
        meta = {"source": wanted, "counts": dict(sorted(counts.items())), "points": int(sum(index.values())),
                "cells": index}
        self._index_path().write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return meta

    def _load(self) -> dict:
        if self._meta is None:
            ip = self._index_path()
            self._meta = json.loads(ip.read_text(encoding="utf-8")) if ip.exists() else self.ensure()
        return self._meta

    def _cell(self, i: int, j: int) -> np.ndarray | None:
        k = (i, j)
        if k not in self._cells:
            name = f"{i}_{j}"
            self._cells[k] = (np.load(self.cache_dir / "cells" / f"{name}.npy")
                              if name in self._load()["cells"] else None)
        return self._cells[k]

    def points(self, bbox) -> np.ndarray:
        """bbox(EPSG:5179) 안 점 (N, 3). 칸 번호 순, 칸 안에서는 원자료 순서 — 같은 입력이면 같은 배열."""
        x0, y0, x1, y1 = bbox
        parts = []
        for i in range(math.floor(x0 / CELL_M), math.floor(x1 / CELL_M) + 1):
            for j in range(math.floor(y0 / CELL_M), math.floor(y1 / CELL_M) + 1):
                arr = self._cell(i, j)
                if arr is None:
                    continue
                m = (arr[:, 0] >= x0) & (arr[:, 0] <= x1) & (arr[:, 1] >= y0) & (arr[:, 1] <= y1)
                if m.any():
                    parts.append(arr[m])
        return np.vstack(parts) if parts else np.empty((0, 3))

    def fingerprint(self, pts: np.ndarray) -> str:
        h = hashlib.sha256(json.dumps(self.settings, sort_keys=True).encode())
        h.update(np.ascontiguousarray(pts, dtype="<f8").tobytes())
        return h.hexdigest()

    def report(self) -> dict:
        meta = self._load()
        return {**self.settings, "files": len(meta["source"]["files"]), "counts": meta["counts"],
                "points": meta["points"]}
