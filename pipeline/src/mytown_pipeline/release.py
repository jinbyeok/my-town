"""릴리스 조립 (DR-05): 동 빌드 여러 개 → 한 릴리스.

  releases/<릴리스>/release.json       manifest — 동마다 tileset 은 ../../regions/<동>/<빌드>/tileset.json
  releases/<릴리스>/search-index.json  지명 색인: 공개 동, 공개 예정 동, 시·구
  current.json                        현재 릴리스 포인터

동 빌드 폴더는 한 번 만들면 바뀌지 않으므로 릴리스는 그 경로만 가리킨다(복사하지 않음). 릴리스 ID는
묶은 빌드 목록과 검색 색인에서 나온다 — 같은 묶음이면 같은 ID.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import GUIDE_VERSION, PIPELINE_VERSION
from .crs import HORIZONTAL, VERTICAL

# 2: 시설 표 (ADR-0014), 3: 가로등·보안등 시설 종류와 주소 (ADR-0016), 4: 건물 외관 (ADR-0019),
# 5: 버스 정류소 시설 종류와 정류소번호 (ADR-0020), 6: 건물 지붕 형태 form (ADR-0023),
# 7: form 의 복도 쪽·색과 _FACADE 벽 종류 3(복도 띠) (ADR-0023),
# 8: 건물 정보 entrances(현관 문 위치)와 _FACADE 벽 종류 4(현관 상자) (ADR-0023), 같은 버전에 form 의 rear·balconyPiers,
#    _FACADE 벽 종류 5(계단실 기둥)·창 벽 넷째 값 2 이상(세대 벽기둥) (ADR-0023)
# 9: 창 배열을 관찰한 건물만 창 벽 값, 측벽 동 번호 없음 (ADR-0024)
SCHEMA_VERSION = 9


def _json_bytes(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def load_cities(repo_root: Path) -> list[dict]:
    d = repo_root / "regions" / "_cities"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.exists() else []


def search_index(cities: list[dict], regions: list[dict], dongs: dict[str, dict]) -> dict:
    """공개 동 + 같은 시의 아직 만들지 않은 동(공개 예정) + 시·구. 시 설정이 없으면 공개 동과 같은 시만."""
    built = {r["code"]: r for r in regions}
    prefixes = [c["codePrefix"] for c in cities]
    if not prefixes:
        prefixes = sorted({r["code"][:4] for r in regions if r.get("code")})
    entries = []
    for code, d in sorted(dongs.items()):
        if code in built:
            r = built[code]
            entries.append({"name": r["name"], "parents": r["parents"], "code": code, "kind": "동",
                            "status": "공개", "regionId": r["id"]})
        elif any(code.startswith(p) for p in prefixes):
            entries.append({"name": d["name"], "parents": d["parents"], "code": code, "kind": "동",
                            "status": "공개 예정"})
    for city in cities:
        members = [r for r in regions if r["code"].startswith(city["codePrefix"])]
        planned = [e for e in entries if e["code"].startswith(city["codePrefix"])]
        if not planned:
            continue
        entries.append({"name": city["name"], "parents": city.get("parents", []), "code": city["codePrefix"],
                        "kind": "시", "status": "공개" if members else "공개 예정",
                        **({"regionIds": sorted(r["id"] for r in members)} if members else {})})
        for gu_code in sorted(city.get("districts", {})):
            gu_entries = [e for e in planned if e["code"].startswith(gu_code)]
            if not gu_entries:
                continue
            gu_name = gu_entries[0]["parents"][-1]
            gu_members = [r for r in members if r["code"].startswith(gu_code)]
            entries.append({"name": gu_name, "parents": gu_entries[0]["parents"][:-1], "code": gu_code,
                            "kind": "구", "status": "공개" if gu_members else "공개 예정",
                            **({"regionIds": sorted(r["id"] for r in gu_members)} if gu_members else {})})
    kind_order = {"시": 0, "구": 1, "동": 2}
    entries.sort(key=lambda e: (e["status"] != "공개", kind_order[e["kind"]], e["name"], e["code"]))
    return {"schemaVersion": SCHEMA_VERSION, "entries": entries}


def assemble_release(repo_root: Path, out_root: Path, builds: dict[str, str]) -> tuple[str, dict]:
    """builds: 동 ID → 빌드 ID. 릴리스를 쓰고 current.json 을 옮긴다."""
    regions, dongs, sources, dev = [], {}, {}, []
    for region_id, build_id in sorted(builds.items()):
        meta = json.loads((out_root / "regions" / region_id / build_id / "build.json").read_text(encoding="utf-8"))
        entry = dict(meta["region"])
        entry["tileset"] = f"../../regions/{region_id}/{build_id}/tileset.json"
        regions.append(entry)
        for d in meta.get("dongs", []):
            dongs.setdefault(d["code"], d)
        for s in meta["sources"]:
            prev = sources.get(s["id"])
            if prev is None or str(s.get("referenceDate") or "") > str(prev.get("referenceDate") or ""):
                sources[s["id"]] = s
        if meta.get("devOnly"):
            dev.append(region_id)
    regions.sort(key=lambda r: (r["parents"], r["name"], r["id"]))
    index = search_index(load_cities(repo_root), regions, dongs)
    index_bytes = _json_bytes(index)
    combo = json.dumps(sorted(builds.items())).encode()
    release = "r" + hashlib.sha256(combo + index_bytes).hexdigest()[:10]
    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "release": release,
        "crs": {"horizontal": HORIZONTAL, "vertical": VERTICAL},
        "pipeline": {"version": PIPELINE_VERSION, "guideVersion": GUIDE_VERSION,
                     "inputsHash": hashlib.sha256(combo).hexdigest()},
        "regions": regions,
        "sources": [sources[k] for k in sorted(sources)],
        "search": "search-index.json",
    }
    if dev:
        manifest["devOnly"] = f"표고 자료 없이 만든 개발용 동 포함 ({', '.join(dev)}) — 공개 불가"
    rel_dir = out_root / "releases" / release
    rel_dir.mkdir(parents=True, exist_ok=True)
    (rel_dir / "search-index.json").write_bytes(index_bytes)
    (rel_dir / "release.json").write_bytes(_json_bytes(manifest))
    tmp = out_root / "current.json.tmp"
    tmp.write_text(json.dumps({"release": release}) + "\n", encoding="utf-8")
    os.replace(tmp, out_root / "current.json")
    return release, manifest
