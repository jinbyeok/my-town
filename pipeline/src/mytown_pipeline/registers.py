"""자료 대장(registers/data-sources.yaml)과 제작 상태(registers/production-status.json) 다루기."""

from __future__ import annotations

import json
from pathlib import Path

import yaml


def load_sources(repo_root: Path) -> dict[str, dict]:
    path = repo_root / "registers" / "data-sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {s["id"]: s for s in data.get("sources", [])}


def source_entry(src: dict, reference_date: str | None) -> dict:
    """릴리스 manifest 에 넣을 출처 항목 (DR-04-3 화면 표시용)."""
    entry = {
        "id": src["id"],
        "name": src["name"],
        "provider": src["provider"],
        "license": src["license"],
        "attribution": src["attribution"],
    }
    if reference_date:
        entry["referenceDate"] = reference_date
    status = src.get("licenseStatus")
    if status and status != "확인 완료":
        entry["status"] = f"이용 조건 {status}"
    return entry


def load_status(repo_root: Path) -> dict:
    path = repo_root / "registers" / "production-status.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"regions": {}}


def update_status(repo_root: Path, region_id: str | None, record: dict) -> None:
    """region_id 가 있으면 그 동 기록을 바꾸고, None 이면 최상위 항목(release 등)을 바꾼다."""
    path = repo_root / "registers" / "production-status.json"
    data = load_status(repo_root)
    data.setdefault("regions", {})
    if region_id is None:
        data.update(record)
    else:
        data["regions"][region_id] = record
    data["regions"] = dict(sorted(data["regions"].items()))
    ordered = {k: data[k] for k in sorted(data) if k != "regions"}
    ordered["regions"] = data["regions"]
    path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
