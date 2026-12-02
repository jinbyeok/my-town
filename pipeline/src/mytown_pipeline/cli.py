"""명령줄 진입점.

  python -m mytown_pipeline survey  --region regions/seongnam-bundang-gumi
  python -m mytown_pipeline build   --region regions/seongnam-bundang-gumi   동 하나 + 릴리스 갱신
  python -m mytown_pipeline build   --all --time-budget 150                   원자료가 있는 모든 동 (이어서 하기)
  python -m mytown_pipeline release                                           제작 상태의 빌드로 릴리스 조립
  python -m mytown_pipeline index-contours                                    전국 등고선 색인 (한 번)
  python -m mytown_pipeline verify
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import GUIDE_VERSION, PIPELINE_VERSION
from .build import build_region, write_report
from .config import load_region
from .gltf import read_glb_json
from .registers import load_status, update_status
from .release import assemble_release
from .survey import survey_region

# 전국 등고선 원본 위치 (저장소 기준). 다른 곳을 쓰려면 --contours
CONTOUR_DIR = "data/raw/seongnam-bundang-gumi/_national/ngii-contour"


def _repo_root() -> Path:
    here = Path.cwd()
    for p in [here, *here.parents]:
        if (p / "registers" / "data-sources.yaml").exists():
            return p
    raise SystemExit("저장소 루트(registers/data-sources.yaml)를 찾지 못했습니다. 저장소 안에서 실행해 주세요.")


def _contour_dem(root: Path, args, log):
    if args.contours == "none":
        return None
    d = root / (args.contours or CONTOUR_DIR)
    if d.exists() and any(d.rglob("N3L_F0010000_*.shp")):
        from .contours import ContourDem, ContourSource

        cache = root / args.cache
        src = ContourSource(d, cache / "contour" / "index")
        return ContourDem(src, cache / "contour" / "dem", log=log)
    if args.contours:
        raise SystemExit(f"{args.contours} 에 등고선 파일(N3L_F0010000_*.shp)이 없습니다.")
    return None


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


def cmd_survey(args) -> int:
    root = _repo_root()
    region = load_region(root / args.region)
    result = survey_region(root, root / args.raw / region.id)
    out = root / "registers" / "surveys" / f"{region.id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"조사 기록: {out.relative_to(root)} ({len(result['items'])}개 자료)")
    return 0


def _targets(root: Path, args) -> list[Path]:
    if args.all:
        dirs = [p.parent for p in sorted((root / "regions").glob("*/region.json"))]
        ready = [d for d in dirs if (root / args.raw / d.name / "vworld" / "manifest.json").exists()]
        return ready
    if not args.region:
        raise SystemExit("--region 또는 --all 이 필요합니다.")
    return [root / r for r in args.region]


def cmd_build(args) -> int:
    root = _repo_root()
    out_root = root / args.out
    contour_dem = _contour_dem(root, args, _log)
    landcover = _landcover(root, args)
    targets = _targets(root, args)
    start = time.monotonic()
    done, left = 0, []
    for n, d in enumerate(targets):
        if args.time_budget and done and time.monotonic() - start > args.time_budget:
            left = targets[n:]
            break
        region = load_region(d)
        t0 = time.monotonic()
        result = build_region(region, repo_root=root, raw_root=root / args.raw, out_root=out_root,
                              contour_dem=contour_dem, landcover=landcover, allow_missing_dem=args.allow_missing_dem, log=_log)
        if not result.reused:
            write_report(root, result)
            done += 1
        update_status(root, region.id, {
            "code": result.report["code"],
            "status": "기본 제작" if result.report["dem"]["available"] else "보류",
            "referenceDate": result.report["referenceDate"],
            "build": result.build,
            "guideVersion": GUIDE_VERSION,
        })
        b = result.report["buildings"]
        tag = "그대로(입력 같음)" if result.reused else f"{time.monotonic() - t0:.0f}초"
        print(f"[{n + 1}/{len(targets)}] {region.id}: 빌드 {result.build} · 건물 {b['inRegion']}동 · "
              f"타일 {result.report['tiles']['detail']}개 · {tag}", flush=True)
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
    parser = argparse.ArgumentParser(prog="mytown", description=f"지도 제작 파이프라인 {PIPELINE_VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("survey")
    sp.add_argument("--region", required=True, help="regions/<지역 ID>")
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

    sb = sub.add_parser("build")
    sb.add_argument("--region", action="append", help="regions/<지역 ID> (여러 번 줄 수 있음)")
    sb.add_argument("--all", action="store_true", help="원자료가 있는 모든 동")
    sb.add_argument("--time-budget", type=float, default=0, help="이 초를 넘으면 새 동을 시작하지 않음")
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

    sv = sub.add_parser("verify")
    sv.add_argument("--out", default="data/build/tiles")
    sv.add_argument("--verbose", action="store_true")
    sv.set_defaults(fn=cmd_verify)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
