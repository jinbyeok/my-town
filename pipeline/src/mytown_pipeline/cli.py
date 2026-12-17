"""명령줄 진입점.

  python -m mytown_pipeline survey  --region regions/seongnam-bundang-gumi
  python -m mytown_pipeline build   --region regions/seongnam-bundang-gumi   동 하나 + 릴리스 갱신
  python -m mytown_pipeline build   --all --time-budget 150                   원자료가 있는 모든 동 (이어서 하기)
  python -m mytown_pipeline build   --all --jobs 4                            동 4개씩 동시에 (기본: 코어 수 − 2)
  python -m mytown_pipeline release                                           제작 상태의 빌드로 릴리스 조립
  python -m mytown_pipeline index-contours                                    전국 등고선 색인 (한 번)
  python -m mytown_pipeline index-safetydata                                  전국 가로등·보안등 색인 (받은 뒤 한 번)
  python -m mytown_pipeline build   --region … --bus-stops none             버스 정류소 없이 (기본: 받은 동에 놓음, ADR-0020)
  python -m mytown_pipeline contour-lock                                      제작 상태의 등고선 잠그기 (운영자 승인 뒤에만, ADR-0018)
  python -m mytown_pipeline migrate-raw                                       원자료를 data/raw/<시도>/<시군구>/<구>/<동>/ 로 옮기기 (ADR-0025)
  python -m mytown_pipeline trial   lotte-jamsil                             도면 기반 건물 시험 지도 — 공개 지도와 따로 (ADR-0031)
  python -m mytown_pipeline verify
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

from . import GUIDE_VERSION, PIPELINE_VERSION
from .build import build_region, write_report
from .config import load_region
from .gltf import read_glb_json
from .registers import load_status, update_status
from .release import assemble_release
from .survey import survey_region

# 전국 등고선 원본 위치 (저장소 기준, 여러 동이 함께 쓰는 자료라 _shared 아래). 다른 곳을 쓰려면 --contours
CONTOUR_DIR = "data/raw/_shared/ngii-contour"


def _repo_root() -> Path:
    here = Path.cwd()
    for p in [here, *here.parents]:
        if (p / "registers" / "data-sources.yaml").exists():
            return p
    raise SystemExit("저장소 루트(registers/data-sources.yaml)를 찾지 못했습니다. 저장소 안에서 실행해 주세요.")


def _contour_dem(root: Path, args, log):
    from .contourlock import ContourLock

    lock = ContourLock.from_repo(root, getattr(args, "contour_lock", None))
    if args.contours == "none":
        _refuse_without_contours(lock, "--contours none")
        return None
    d = root / (args.contours or CONTOUR_DIR)
    if d.exists() and any(d.rglob("N3L_F0010000_*.shp")):
        from .contours import ContourDem, ContourSource

        cache = root / args.cache
        src = ContourSource(d, cache / "contour" / "index")
        return ContourDem(src, cache / "contour" / "dem", log=log, roads=_road_heights(root, args), lock=lock)
    if args.contours:
        raise SystemExit(f"{args.contours} 에 등고선 파일(N3L_F0010000_*.shp)이 없습니다.")
    _refuse_without_contours(lock, f"등고선 원자료 없음({CONTOUR_DIR})")
    return None


def _refuse_without_contours(lock, why: str) -> None:
    """등고선이 잠겨 있으면 등고선 없이(보조 DEM·평면) 제작하지 않는다 — 지형이 바뀐다 (ADR-0018)."""
    if lock is not None:
        raise SystemExit(f"등고선이 잠겨 있어({lock.path.name}) 등고선 없이 제작하지 않습니다: {why}. "
                         "운영자가 승인한 경우에만 --contour-lock none 을 붙입니다.")


def _terrain_dem(root: Path, args, log, verify: bool = False):
    """등고선 지형 위에 브이월드 DEM 타일을 얹는다 (ADR-0032). --dem none 이면 등고선 지형만."""
    from .vworlddem import DemLockError, open_dem

    try:
        return open_dem(root, _contour_dem(root, args, log), getattr(args, "dem", None), verify=verify)
    except DemLockError as e:
        raise SystemExit(str(e)) from None


def _road_heights(root: Path, args):
    """정밀도로지도 일반도로 높이 (ADR-0017). 받은 동의 주행경로링크를 모두 모은 색인. 'none' 이면 등고선만."""
    from .roadheights import RoadHeights

    if getattr(args, "road_heights", None) == "none":
        return None
    return RoadHeights(root / getattr(args, "raw", "data/raw"), root / args.cache / "roadheights")


def _landcover(root: Path, args):
    """지표 피복 원자료 (ADR-0008). 기본 폴더가 없으면 피복 없이 제작한다."""
    from .landcover import LANDCOVER_DIR, LandcoverSource

    if args.landcover == "none":
        return None
    d = root / (args.landcover or LANDCOVER_DIR)
    if d.exists() and any(d.rglob("*.shp")):
        return LandcoverSource(d)
    if args.landcover:
        raise SystemExit(f"{args.landcover} 에 토지피복지도 SHP 가 없습니다.")
    return None


def _log(msg: str) -> None:
    print(msg, flush=True)


def _lights(root: Path, args):
    """가로등·보안등 전국 색인 (ADR-0016). 받은 자료가 없으면 None — 등 없이 제작한다."""
    from .lights import LightSource

    if getattr(args, "lights", None) == "none":
        return None
    src = LightSource.from_repo(root, args.cache)
    return src if any(ix.sets() for ix in src.indexes) else None


def _bus_stops(root: Path, args):
    """버스 정류소 (ADR-0020). 받은 자료가 없으면 None — 정류소 없이 제작한다."""
    from .busstops import BusStopSource

    if getattr(args, "bus_stops", None) == "none":
        return None
    src = BusStopSource.from_repo(root)
    return src if src.manifest_path.exists() else None


def cmd_survey(args) -> int:
    root = _repo_root()
    region = load_region(resolve_region(root, args.region))
    result = survey_region(root, root / args.raw, region)
    out = root / "registers" / "surveys" / f"{region.id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"조사 기록: {out.relative_to(root)} ({len(result['items'])}개 자료)")
    return 0


def cmd_migrate_raw(args) -> int:
    """예전 구조(data/raw/<지역 ID>/)의 동 폴더를 행정구역 단계 폴더(data/raw/<시도>/<시군구>/<구>/<동>/)로 옮긴다 (ADR-0025).

    같은 드라이브 안에서 이름만 바꾸므로 파일 내용·시각이 그대로이고, 입력 해시·색인 열쇠는 지역 ID 로 정해진다.
    여러 번 실행해도 된다(이미 옮긴 동은 건너뜀). 옮길 곳에 같은 내용의 파일이 이미 있으면(Git 이 추적하는 manifest.json 을
    pull 이 먼저 옮겨 둔 경우) 합치고, 내용이 다른 파일이 있으면 아무것도 옮기지 않고 멈춘다.
    """
    root = _repo_root()
    raw_root = root / args.raw
    plans = []
    for cfg in sorted((root / "regions").glob("*/region.json")):
        region = load_region(cfg.parent)
        src, dst = raw_root / region.id, region.raw_dir(raw_root)
        if not src.is_dir() or src == dst:
            continue
        files = sorted(p for p in src.rglob("*") if p.is_file())
        clash = [p.relative_to(src).as_posix() for p in files
                 if (dst / p.relative_to(src)).exists() and (dst / p.relative_to(src)).read_bytes() != p.read_bytes()]
        if clash:
            raise SystemExit(f"{region.id}: 옮길 곳({dst.relative_to(root).as_posix()})에 내용이 다른 파일이 있습니다: "
                             f"{', '.join(clash[:5])}. 어느 쪽을 남길지 정한 뒤 다시 실행해 주세요. 아무것도 옮기지 않았습니다.")
        plans.append((src, dst, files))
    for src, dst, files in plans:
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
        else:
            for p in files:
                t = dst / p.relative_to(src)
                if t.exists():
                    p.unlink()  # 같은 내용 (위에서 확인)
                else:
                    t.parent.mkdir(parents=True, exist_ok=True)
                    p.rename(t)
            for d in sorted((p for p in src.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                d.rmdir()
            src.rmdir()
        print(f"{src.relative_to(root).as_posix()} → {dst.relative_to(root).as_posix()}")
    print(f"옮긴 동 {len(plans)}개")
    return 0


def resolve_region(root: Path, name: str) -> Path:
    """--region 값 → 지역 폴더. 폴더 경로(regions/<ID>, 저장소 루트·현재 폴더 기준), 지역 ID(seongnam-bundang-gumi),
    ID 끝 이름(gumi), 동 이름(구미동) 가운데 하나. 여러 지역에 맞거나 맞는 지역이 없으면 후보를 알려 주고 멈춘다."""
    for d in (Path.cwd() / name, root / name, root / "regions" / name):
        if (d / "region.json").exists():
            return d
    configs = []
    for path in sorted((root / "regions").glob("*/region.json")):
        try:
            configs.append((path.parent, json.loads(path.read_text(encoding="utf-8")).get("name", "")))
        except (OSError, ValueError):
            continue
    key = name.strip().strip("/\\").lower()
    hits = [d for d, n in configs if n == name.strip()] or [d for d, _ in configs if d.name.endswith("-" + key)]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise SystemExit(f"--region {name!r} 에 맞는 지역이 여러 개입니다: {', '.join(d.name for d in hits)}"
                         " — 지역 ID 로 주세요.")
    near = [f"{d.name}({n})" for d, n in configs if key and (key in d.name or key in n)]
    hint = f" 비슷한 지역: {', '.join(near[:8])}." if near else ""
    raise SystemExit(f"--region {name!r} 에 맞는 지역이 없습니다.{hint}"
                     " regions/<지역 ID>, 지역 ID, ID 끝 이름(예: gumi), 동 이름(예: 구미동) 가운데 하나로 주세요.")


def _targets(root: Path, args) -> list[Path]:
    if args.all:
        raw_root = root / args.raw
        regions = [load_region(p.parent) for p in sorted((root / "regions").glob("*/region.json"))]
        old = [r.id for r in regions
               if r.raw_dir(raw_root) != raw_root / r.id and (raw_root / r.id / "vworld" / "manifest.json").exists()]
        if old:
            raise SystemExit(f"원자료가 예전 위치(data/raw/<지역 ID>/)에 있는 동이 {len(old)}개 있습니다(예: {old[0]}). "
                             "python -m mytown_pipeline migrate-raw 로 행정구역 단계 폴더로 옮긴 뒤 다시 실행해 주세요.")
        return [r.directory for r in regions if (r.raw_dir(raw_root) / "vworld" / "manifest.json").exists()]
    if not args.region:
        raise SystemExit("--region 또는 --all 이 필요합니다.")
    return [resolve_region(root, r) for r in args.region]


# ── 동 빌드 (병렬) ───────────────────────────────────────────
# 동마다 산출물이 따로이고 같은 입력이면 같은 바이트이므로(AG-05) 여러 프로세스로 나눠 만들어도 결과가 같다.
# 등고선·피복 원자료 객체는 프로세스마다 한 번 만든다. 제작 상태·보고서 쓰기와 릴리스 조립은 주 프로세스가 한다.
_WORKER: dict = {}


def _worker_init(root: str, contours, cache: str, landcover, allow_missing_dem: bool, lights=None,
                 raw: str = "data/raw", road_heights=None, contour_lock=None, bus_stops=None, dem=None) -> None:
    r = Path(root)
    opts = argparse.Namespace(contours=contours, cache=cache, landcover=landcover, lights=lights, raw=raw,
                              road_heights=road_heights, contour_lock=contour_lock, bus_stops=bus_stops, dem=dem)
    _WORKER.update(root=r, contour_dem=_terrain_dem(r, opts, _log), landcover=_landcover(r, opts),
                   lights=_lights(r, opts), bus_stops=_bus_stops(r, opts), allow_missing_dem=allow_missing_dem)


def _build_one(region_dir: str, raw: str, out: str):
    w = _WORKER
    region = load_region(Path(region_dir))
    t0 = time.monotonic()
    result = build_region(region, repo_root=w["root"], raw_root=w["root"] / raw, out_root=w["root"] / out,
                          contour_dem=w["contour_dem"], landcover=w["landcover"], lights=w["lights"],
                          bus_stops=w["bus_stops"],
                          allow_missing_dem=w["allow_missing_dem"], log=_log)
    return region.id, result, time.monotonic() - t0, _peak_memory_mb()


def _peak_memory_mb() -> int | None:
    """이 프로세스의 최대 메모리(MB). --jobs 를 정할 때 참고하도록 기록에 남긴다. 알 수 없으면 None."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                   "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                   "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            c = Counters()
            c.cb = ctypes.sizeof(c)
            return c.PeakWorkingSetSize // 2**20 if k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), c, c.cb) else None
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak // 2**20 if sys.platform == "darwin" else peak // 1024
    except Exception:  # noqa: BLE001 — 기록용 값일 뿐이다
        return None


def default_jobs() -> int:
    """기본 작업 프로세스 수: 코어 수 − 2 (화면·다른 일 몫), 최대 6."""
    return max(1, min(6, (os.cpu_count() or 2) - 2))


def cmd_build(args) -> int:
    root = _repo_root()
    targets = _targets(root, args)
    jobs = max(1, min(args.jobs or default_jobs(), len(targets)))
    init = (str(root), args.contours, args.cache, args.landcover, args.allow_missing_dem, args.lights, args.raw,
            args.road_heights, args.contour_lock, args.bus_stops, args.dem)
    _terrain_dem(root, args, _log, verify=True)  # 타일 묶음이 잠금 기록과 같은지 제작 전에 한 번 본다 (ADR-0032)
    roads = _road_heights(root, args) if args.contours != "none" else None
    if roads is not None:  # 표고 블록이 함께 읽는 색인 — 작업 프로세스보다 먼저 여기서 맞춘다 (ADR-0017)
        meta = roads.ensure(_log)
        print(f"정밀도로지도 도로 높이: 링크 {meta['counts'].get('links', 0):,}개 · 점 {meta['points']:,}개"
              f" (받은 동 {len(meta['source']['files'])}개)", flush=True)
    lights = _lights(root, args)
    if lights is not None:  # 작업 프로세스들이 함께 읽으므로 색인은 먼저 여기서 만든다
        # 가로등·보안등은 선택 자료: 색인을 만들지 못하거나 쪽 파일이 빠졌으면 알리고 그 자료 없이 제작한다
        lights.ensure(_log)
        for dataset, sm in lights.summary().items():
            if miss := sm["filesMissing"]:
                more = f" 외 {len(miss) - 1}개" if len(miss) > 1 else ""
                print(f"{dataset}: 다 받았다고 적혔지만 쪽 파일이 빠진 묶음 {len(miss)}개({miss[0]}{more})는 쓰지 않습니다"
                      " — 그 동에는 등을 놓지 않음 (tools/fetch-safetydata.mjs 로 다시 받기)", flush=True)
            if sm["status"] == "incomplete":
                print(f"{dataset}: 아직 다 받은 묶음이 없어 이번 제작에는 쓰지 않습니다 (tools/fetch-safetydata.mjs 로 이어 받기)")
            elif sm["status"] == "ready":
                parts = (["전국"] if sm["national"] else []) + ([f"받은 동 {len(sm['emd'])}개"] if sm["emd"] else [])
                print(f"{dataset}: {' + '.join(parts)} — 받지 않은 동에는 놓지 않음", flush=True)
    stops = _bus_stops(root, args)
    if stops is not None:
        print(f"버스 정류소: 받은 동 {len(stops.fetched_regions())}개 — 받지 않은 동에는 놓지 않음 (tools/fetch-gbis.mjs)",
              flush=True)
    start = time.monotonic()
    count = {"finished": 0, "built": 0}

    def over_budget() -> bool:
        return bool(args.time_budget and count["built"] and time.monotonic() - start > args.time_budget)

    def finish(region_id: str, result, seconds: float, peak_mb) -> None:
        if not result.reused:
            write_report(root, result)
            count["built"] += 1
        update_status(root, region_id, {
            "code": result.report["code"],
            "status": "기본 제작" if result.report["dem"]["available"] else "보류",
            "referenceDate": result.report["referenceDate"],
            "build": result.build,
            "guideVersion": GUIDE_VERSION,
        })
        count["finished"] += 1
        b = result.report["buildings"]
        tag = "그대로(입력 같음)" if result.reused else f"{seconds:.0f}초"
        mem = f" · 최대 메모리 {peak_mb:,} MB" if peak_mb and jobs > 1 else ""
        print(f"[{count['finished']}/{len(targets)}] {region_id}: 빌드 {result.build} · 건물 {b['inRegion']}동 · "
              f"타일 {result.report['tiles']['detail']}개 · {tag}{mem}", flush=True)

    queue = list(targets)
    if jobs == 1:
        _worker_init(*init)
        while queue and not over_budget():
            finish(*_build_one(str(queue.pop(0)), args.raw, args.out))
    else:
        print(f"동 {len(targets)}개를 작업 프로세스 {jobs}개로 만듭니다.", flush=True)
        error = None
        with ProcessPoolExecutor(jobs, initializer=_worker_init, initargs=init) as pool:
            running = {}
            while queue or running:
                while queue and len(running) < jobs and error is None and not over_budget():
                    d = queue.pop(0)
                    running[pool.submit(_build_one, str(d), args.raw, args.out)] = d
                if not running:
                    break
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for f in sorted(finished, key=lambda f: str(running[f])):
                    d = running.pop(f)
                    try:
                        finish(*f.result())
                    except Exception as e:  # noqa: BLE001 — 돌고 있는 동은 마치고 나서 다시 던진다
                        print(f"{d.name}: 제작 실패 — {e!r}", flush=True)
                        error = error or e
        if error is not None:
            raise error
    left = queue
    if left:
        print(f"시간 예산을 넘어 {len(left)}개 동은 다음 실행에서 이어 합니다.")
    if not args.no_release:
        return cmd_release(args)
    return 0


def cmd_release(args) -> int:
    root = _repo_root()
    out_root = root / args.out
    status = load_status(root)
    builds = {}
    for rid, rec in status.get("regions", {}).items():
        bid = rec.get("build")
        if bid and (out_root / "regions" / rid / bid / "build.json").exists():
            builds[rid] = bid
    if not builds:
        print("릴리스로 묶을 동 빌드가 없습니다.")
        return 1
    release, manifest = assemble_release(root, out_root, builds)
    update_status(root, None, {"release": release})
    print(f"릴리스 {release}: 동 {len(manifest['regions'])}개 → {args.out}/releases/{release}")
    return 0


def cmd_index_contours(args) -> int:
    root = _repo_root()
    dem = _contour_dem(root, args, _log)
    if dem is None:
        raise SystemExit(f"등고선 파일이 없습니다: {CONTOUR_DIR} 에 두세요.")
    t0 = time.monotonic()
    dem.source.ensure_index(log=_log)
    n = sum(dem.source.index(i).offsets.size for i in range(len(dem.source.paths)))
    print(f"색인 완료: 파일 {len(dem.source.paths)}개, 등고선 {n:,}개 ({time.monotonic() - t0:.0f}초)")
    return 0


def cmd_contour_lock(args) -> int:
    """제작 상태(릴리스)의 동 빌드들이 쓴 표고 블록을 잠근다 (ADR-0018). 운영자 승인 뒤에만 실행한다."""
    from .config import BuildParams
    from .contourlock import ContourLockError, release_blocks, write_lock
    from .contours import ALGORITHM, GridParams

    root = _repo_root()
    cache_dem = root / args.cache / "contour" / "dem"
    status = json.loads((root / "registers" / "production-status.json").read_text(encoding="utf-8"))
    try:
        blocks, _, no_contour = release_blocks(root, cache_dem)
        if not blocks:
            raise ContourLockError("잠글 표고 블록이 없습니다 (등고선으로 만든 동 빌드가 없음).")
        data = write_lock(root, cache_dem, blocks, status.get("release"), ALGORITHM, GridParams(), BuildParams(),
                          replace=args.replace)
    except ContourLockError as err:
        raise SystemExit(str(err)) from err
    print(f"등고선 잠금: 블록 {len(data['blocks'])}개 (릴리스 {data['release']}) → registers/contour-lock.json, "
          f"보관본 {data['store']}/")
    if no_contour:
        print(f"등고선 없이 만든 동 {len(no_contour)}개는 잠그지 않았습니다: {', '.join(no_contour)}")
    return 0


def cmd_index_safetydata(args) -> int:
    root = _repo_root()
    from .lights import LightSource

    src = LightSource.from_repo(root, args.cache)
    t0 = time.monotonic()
    built = 0
    for ix in src.indexes:
        st = ix.status()
        if st == "missing":
            print(f"{ix.kind.name}: 받은 자료가 없습니다 (node tools/fetch-safetydata.mjs --region <지역>)")
            continue
        for ps in ix.sets():
            if ps.files_missing:
                print(f"{ix.kind.name} {ps.rel or '전국'}: 다 받았다고 적혔지만 쪽 파일 {len(ps.missing_files)}개가 없어"
                      " 쓰지 않습니다 — 받기 도구(tools/fetch-safetydata.mjs)로 다시 받아 주세요")
            elif not ps.complete:
                print(f"{ix.kind.name} {ps.rel or '전국'}: 아직 다 받지 않았습니다 ({len(ps.manifest['files'])}/"
                      f"{ps.manifest.get('pages')}쪽) — 같은 명령으로 이어 받아 주세요")
        if st == "incomplete":
            continue
        meta = ix.build(_log) if st == "stale" or args.force else ix.meta()
        built += 1
        cov = meta.get("coverage") or {}
        print(f"{ix.kind.name}: {meta['counts'].get('indexed', 0):,}개 · 좌표계 {meta['settings']['crs']}"
              f" · {'전국 · ' if cov.get('national') else ''}받은 동 {len(cov.get('emd') or {})}개"
              f" · 항목 {json.dumps(meta['settings']['fieldsUsed'], ensure_ascii=False)}")
    print(f"색인 {built}개 ({time.monotonic() - t0:.0f}초)")
    return 0 if built else 1


def cmd_trial(args) -> int:
    """도면 기반 건물 시험 지도 (ADR-0031). 제작 상태·현재 릴리스·등고선은 건드리지 않는다."""
    from .trial import TRIALS_DIR, TRIAL_FILE, build_trial

    root = _repo_root()
    trial_dir = root / TRIALS_DIR / args.name
    if not (trial_dir / TRIAL_FILE).exists():
        raise SystemExit(f"{TRIALS_DIR}/{args.name}/{TRIAL_FILE} 이 없습니다.")
    out = root / args.out / args.name
    r = build_trial(root, trial_dir, out)
    for d in r["report"]["drawings"]["drawn"]:
        print(f"  {d['id']}: 높이 {d['heightM']} m, 부품 {d['parts']}개, 바닥 {d['footprintM2']:,.0f} m²")
    print(f"시험 지도 {args.name}: 빌드 {r['build']}, 릴리스 {r['release']}, 삼각형 {r['triangles']:,}개,"
          f" {r['bytes'] / 1024:,.0f} KB → {args.out}/{args.name}")
    return 0


def cmd_verify(args) -> int:
    """릴리스 구조 검사: 포인터, manifest, tileset이 가리키는 모든 파일, GLB 헤더."""
    root = _repo_root()
    out = root / args.out
    pointer = json.loads((out / "current.json").read_text(encoding="utf-8"))
    rel_dir = out / "releases" / pointer["release"]
    manifest = json.loads((rel_dir / "release.json").read_text(encoding="utf-8"))
    problems = []
    total = 0
    for region in manifest["regions"]:
        if region["status"] != "공개":
            continue
        ts_path = (rel_dir / region["tileset"]).resolve()
        if out.resolve() not in ts_path.parents:
            problems.append(f"{region['id']}: tileset 이 배포 폴더 밖을 가리킵니다")
            continue
        tileset = json.loads(ts_path.read_text(encoding="utf-8"))
        stack = [tileset["root"]]
        count = 0
        while stack:
            tile = stack.pop()
            stack.extend(tile.get("children", []))
            uri = tile.get("content", {}).get("uri")
            if not uri:
                continue
            path = ts_path.parent / uri
            if not path.exists():
                problems.append(f"없음: {path.relative_to(out.resolve())}")
                continue
            try:
                read_glb_json(path.read_bytes())
            except ValueError as err:
                problems.append(f"{path}: {err}")
            count += 1
        total += count
        if args.verbose:
            print(f"{region['id']}: 타일 {count}개 확인")
    if not (rel_dir / manifest["search"]).exists():
        problems.append("검색 색인 없음")
    print(f"릴리스 {pointer['release']}: 동 {len(manifest['regions'])}개, 타일 {total}개 확인")
    for p in problems:
        print("문제:", p)
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    # 한글 Windows 콘솔(cp949)은 '—' 같은 글자를 못 써서 오류 메시지를 찍다가 진짜 오류를 가린다
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="mytown", description=f"지도 제작 파이프라인 {PIPELINE_VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("survey")
    sp.add_argument("--region", required=True, help="regions/<지역 ID>, 지역 ID, ID 끝 이름(gumi) 또는 동 이름(구미동)")
    sp.add_argument("--raw", default="data/raw")
    sp.set_defaults(fn=cmd_survey)

    def common(p):
        p.add_argument("--out", default="data/build/tiles")
        p.add_argument("--raw", default="data/raw")
        p.add_argument("--cache", default="data/cache")
        p.add_argument("--contours", default=None,
                       help=f"등고선 폴더 (기본: {CONTOUR_DIR}, 'none' 이면 쓰지 않음)")
        p.add_argument("--landcover", default=None,
                       help="토지피복지도 폴더 (기본: data/raw/_shared/me-landcover, 'none' 이면 쓰지 않음)")
        p.add_argument("--road-heights", default=None,
                       help="정밀도로지도 일반도로 높이로 지형 맞추기 ('none' 이면 등고선만, ADR-0017)")
        p.add_argument("--lights", default=None,
                       help="가로등·보안등 ('none' 이면 쓰지 않음, 기본: data/raw/_shared/safetydata 에 받은 것)")
        p.add_argument("--bus-stops", default=None,
                       help="버스 정류소 ('none' 이면 쓰지 않음, 기본: data/raw/_shared/gbis/stations 에 받은 것)")
        p.add_argument("--contour-lock", default=None,
                       help="등고선 잠금 (기본: registers/contour-lock.json 이 있으면 씀). "
                            "'none' 은 운영자가 등고선 변경을 승인했을 때만 (ADR-0018)")
        p.add_argument("--dem", default=None, choices=("none",),
                       help="브이월드 DEM 타일 지형 (기본: data/raw/_shared/vworld-dem 이 있으면 씀). "
                            "'none' 은 등고선 지형으로 되돌려 견줄 때만 (ADR-0032)")

    sb = sub.add_parser("build")
    sb.add_argument("--region", action="append", help="regions/<지역 ID>, 지역 ID, ID 끝 이름(gumi) 또는 동 이름(구미동) (여러 번 줄 수 있음)")
    sb.add_argument("--all", action="store_true", help="원자료가 있는 모든 동")
    sb.add_argument("--time-budget", type=float, default=0, help="이 초를 넘으면 새 동을 시작하지 않음")
    sb.add_argument("--jobs", type=int, default=0,
                    help="동시에 만드는 동 수 (기본: 코어 수 − 2, 최대 6). 1이면 한 프로세스에서 차례로")
    sb.add_argument("--no-release", action="store_true", help="릴리스를 조립하지 않음")
    sb.add_argument("--allow-missing-dem", action="store_true", help="개발용: 표고 자료 없이 평면으로 제작")
    common(sb)
    sb.set_defaults(fn=cmd_build)

    sr = sub.add_parser("release")
    common(sr)
    sr.set_defaults(fn=cmd_release)

    si = sub.add_parser("index-contours")
    common(si)
    si.set_defaults(fn=cmd_index_contours)

    sl = sub.add_parser("index-safetydata", help="받은 전국 가로등·보안등을 동별로 읽을 수 있게 칸 색인으로 (ADR-0016)")
    common(sl)
    sl.add_argument("--force", action="store_true", help="색인이 최신이어도 다시 만들기")
    sl.set_defaults(fn=cmd_index_safetydata)

    sc = sub.add_parser("contour-lock", help="제작 상태의 등고선(표고 블록)을 잠근다 — 운영자 승인 뒤에만 (ADR-0018)")
    sc.add_argument("--cache", default="data/cache")
    sc.add_argument("--replace", action="store_true", help="이미 잠근 등고선을 바꿔 다시 잠그기 (운영자 승인 필요)")
    sc.set_defaults(fn=cmd_contour_lock)

    sm = sub.add_parser("migrate-raw", help="예전 구조(data/raw/<지역 ID>/)의 원자료를 행정구역 단계 폴더로 옮긴다 (ADR-0025)")
    sm.add_argument("--raw", default="data/raw")
    sm.set_defaults(fn=cmd_migrate_raw)

    st = sub.add_parser("trial", help="도면 기반 건물 시험 지도를 공개 지도와 따로 만든다 (ADR-0031)")
    st.add_argument("name", help="regions/_trials/<이름>")
    st.add_argument("--out", default="data/build/trials")
    st.set_defaults(fn=cmd_trial)

    sv = sub.add_parser("verify")
    sv.add_argument("--out", default="data/build/tiles")
    sv.add_argument("--verbose", action="store_true")
    sv.set_defaults(fn=cmd_verify)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
