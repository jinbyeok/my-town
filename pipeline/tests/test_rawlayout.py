"""원자료 폴더 구조 (ADR-0025): data/raw/<시도>/<시군구>/<구>/<동>/. 폴더를 어디에 두든 입력 해시·색인 열쇠는 지역 ID 로 같다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mytown_pipeline import cli
from mytown_pipeline.build import build_region
from mytown_pipeline.config import find_raw, load_region
from mytown_pipeline.register import BuildingRegister
from mytown_pipeline.roadheights import RoadHeights

from .conftest import TEST_RAW
from .test_contours import CX, CY
from .test_roadheights import link, write_links

GUMI = Path("경기도", "성남시", "분당구", "구미동")


def test_region_raw_dir_follows_admin_names(repo: Path):
    region = load_region(repo / "regions" / "test-dong")
    assert region.raw_dir(repo / "data" / "raw") == repo / TEST_RAW
    assert (repo / TEST_RAW / "vworld" / "manifest.json").exists()


@pytest.mark.parametrize("bad", ["_shared", "가/나", "가\\나", " 시험동", "..", ""])
def test_admin_name_that_cannot_be_a_folder_is_refused(repo: Path, bad: str):
    p = repo / "regions" / "test-dong" / "region.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps({**cfg, "name": bad}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="원자료 폴더 이름"):
        load_region(p.parent)


def _manifest(d: Path, body: dict) -> None:
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")


def test_find_raw_reads_region_id_from_manifest_at_any_depth(tmp_path: Path):
    raw = tmp_path / "raw"
    _manifest(raw / GUMI / "vworld", {"region": "seongnam-bundang-gumi"})
    _manifest(raw / "경기도" / "오산시" / "궐동" / "vworld", {"region": "kr-41370-gwol"})  # 구가 없는 시
    _manifest(raw / "old-dong" / "vworld", {})  # manifest 에 지역 ID 가 없으면 동 폴더 이름
    _manifest(raw / "_shared" / "x" / "vworld", {"region": "shared"})  # 공용 폴더는 동이 아니다
    got = [(rid, d.relative_to(raw).as_posix()) for rid, d in find_raw(raw, "vworld")]
    assert got == [("kr-41370-gwol", "경기도/오산시/궐동/vworld"), ("old-dong", "old-dong/vworld"),
                   ("seongnam-bundang-gumi", "경기도/성남시/분당구/구미동/vworld")]

    _manifest(raw / "seongnam-bundang-gumi" / "vworld", {"region": "seongnam-bundang-gumi"})  # 옮기다 만 상태
    with pytest.raises(ValueError, match="여러 곳"):
        find_raw(raw, "vworld")


def test_road_heights_index_inputs_do_not_depend_on_folders(tmp_path: Path):
    """동 폴더를 행정구역 단계로 옮겨도 도로 높이 색인이 원하는 입력이 같다 — 등고선 블록 열쇠가 그대로다 (ADR-0018)."""
    feats = [link("L1", 1, [(CX, CY, 100), (CX + 100, CY, 110)])]
    flat, nested = tmp_path / "flat", tmp_path / "nested"
    write_links(flat, "seongnam-bundang-gumi", feats)
    write_links(nested / GUMI.parent, GUMI.name, feats)
    mp = nested / GUMI / "vworld" / "manifest.json"
    mp.write_text(json.dumps({**json.loads(mp.read_text(encoding="utf-8")), "region": "seongnam-bundang-gumi"}),
                  encoding="utf-8")
    a = RoadHeights(flat, tmp_path / "cache_a")
    b = RoadHeights(nested, tmp_path / "cache_b")
    assert a._wanted() == b._wanted()
    assert b.files()[0][0] == "seongnam-bundang-gumi"


def test_register_input_name_is_region_id_not_folder(tmp_path: Path):
    raw = tmp_path / "raw"
    _manifest(raw / GUMI / "building-register",
              {"region": "seongnam-bundang-gumi", "query": {"sigunguCd": "41135", "bjdongCd": "11400"}})
    (raw / GUMI / "building-register" / "title.json").write_text(json.dumps({"items": []}), encoding="utf-8")
    idx = BuildingRegister(raw).load({"4113511400"})
    assert list(idx.file_hashes) == ["building-register/seongnam-bundang-gumi/title.json"]


def test_migrate_raw_moves_old_layout(repo: Path, monkeypatch, capsys):
    old = repo / "data" / "raw" / "test-dong"
    (repo / TEST_RAW).rename(old)  # 예전 구조: data/raw/<지역 ID>/
    region = load_region(repo / "regions" / "test-dong")
    with pytest.raises(FileNotFoundError, match="migrate-raw"):
        build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out")
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit, match="migrate-raw"):
        cli.main(["build", "--all", "--no-release"])

    assert cli.main(["migrate-raw"]) == 0
    assert (repo / TEST_RAW / "vworld" / "manifest.json").exists() and not old.exists()
    assert cli.main(["migrate-raw"]) == 0  # 다시 실행해도 된다
    assert capsys.readouterr().out.rstrip().endswith("옮긴 동 0개")


def test_migrate_raw_merges_manifest_that_git_moved_first(repo: Path, monkeypatch):
    """다른 PC에서 pull 하면 Git 이 추적하는 manifest.json 만 먼저 새 위치로 간다. 같은 내용이면 합쳐서 옮긴다."""
    old = repo / "data" / "raw" / "test-dong"
    new = repo / TEST_RAW
    new.rename(old)
    (new / "vworld").mkdir(parents=True)
    (old / "vworld" / "manifest.json").rename(new / "vworld" / "manifest.json")  # pull 이 옮긴 manifest
    (old / "vworld" / "manifest.json").write_bytes((new / "vworld" / "manifest.json").read_bytes())  # 같은 내용이 남은 경우
    files = sorted(p.relative_to(old).as_posix() for p in old.rglob("*") if p.is_file())
    monkeypatch.chdir(repo)

    (new / "vworld" / "boundary.geojson").write_text("{}", encoding="utf-8")  # 내용이 다른 파일 → 멈춤
    with pytest.raises(SystemExit, match="내용이 다른 파일"):
        cli.main(["migrate-raw"])
    assert (old / "vworld" / "boundary.geojson").exists()  # 아무것도 옮기지 않았다

    (new / "vworld" / "boundary.geojson").unlink()
    assert cli.main(["migrate-raw"]) == 0
    assert not old.exists()
    assert set(files) <= {p.relative_to(new).as_posix() for p in new.rglob("*") if p.is_file()}
    region = load_region(repo / "regions" / "test-dong")
    assert build_region(region, repo_root=repo, raw_root=repo / "data" / "raw", out_root=repo / "out").build
