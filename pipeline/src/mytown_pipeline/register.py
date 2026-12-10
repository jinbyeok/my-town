"""건축물대장 표제부로 건물 높이·층수·용도의 근거를 잇는다 (ADR-0009).

표제부에는 도형이 없다. 브이월드 건물(도로명주소 건물)의 건물관리번호 앞 19자리가 필지 고유번호(PNU)이므로
같은 필지의 대장 건물과 건물 도형을 다음 순서로 짝짓는다.

1. 동 명칭: 도형의 `buld_nm_dc`(예: 106동)와 대장의 `dongNm`이 같은 것이 하나뿐 → 출처 값
   건물 이름: 도형의 `buld_nm`(예: 주경기장)과 대장의 `bldNm`이 필지 안에서 양쪽 모두 하나씩만 같음 → 출처 값
   (같은 이름이 필지에 둘 이상이면 — 단지 이름을 함께 쓰는 아파트 동처럼 — 쓰지 않는다. 대장의 `dongNm`이 다른 이름이면
   `bldNm`은 단지·학교 이름이므로(예: 하이츠빌리지 101동 / 경비실) 쓰지 않고, 건축면적이 3배 넘게 다르면 쓰지 않는다)
2. 필지 1:1: 남은 도형과 남은 대장 건물이 하나씩이고 건축면적이 도형 면적과 3배 넘게 다르지 않음 → 출처 값
3. 건축면적 대조: 남은 것끼리 면적비가 가장 가까운 쌍부터(2배 이내) → 연결이 추정이므로 추정값

대장 폴더(`data/raw/<시도>/<시군구>/<구>/<동>/building-register`, ADR-0024)는 조회한 법정동 코드로 찾으므로 이웃 동 건물도 그 동의 대장으로
잇는다. 건물관리번호의 법정동 코드로 받은 대장이 없으면(예: 중앙동 건물이 옛 코드 41133102를 씀) 제작하는 동의
대장에서 같은 지번을 찾는다. 짝을 못 찾은 건물은 브이월드 층수 → 1층 가정 순으로 그대로 둔다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import find_raw
from .sources import sha256_file

REGISTER_DIR = "building-register"
SOURCE_ID = "molit-building-register"
ALGORITHM = "bldrgst-title-v2"  # v2: 건물 이름 짝짓기 (탄천종합운동장 경기장 높이가 뒤바뀌던 문제)

MAX_HEIGHT_M = 400.0
STOREY_M = (1.5, 15.0)  # 높이/지상층수가 이 범위를 벗어나면 대장 높이를 쓰지 않는다
ONE_TO_ONE_MAX_RATIO = 3.0
AREA_MAX_RATIO = 2.0

# 대장 필지 구분(platGbCd) → PNU 11번째 자리. 블록(2)은 지번이 아니어서 잇지 않는다.
PLAT_TO_PNU = {"0": "1", "1": "2"}


def _num(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0.0
    return x if x == x and x > 0 else 0.0


def _text(v) -> str:
    return str(v).strip() if v is not None else ""


def norm_dong(name) -> str:
    """'106동', '106', '제106동', '가동 (부속)' 을 같은 열쇠로."""
    s = re.sub(r"\(.*?\)", "", _text(name)).replace(" ", "")
    s = re.sub(r"^제", "", s)
    s = re.sub(r"동$", "", s)
    return s


def norm_name(name) -> str:
    """'주경기장', '주경기장 ', '주경기장(관람석)' 을 같은 열쇠로. 비교만 하고 화면에는 쓰지 않는다."""
    return re.sub(r"\(.*?\)", "", _text(name)).replace(" ", "").casefold()


def pnu_of_record(it: dict) -> str | None:
    sgg, bjd = _text(it.get("sigunguCd")), _text(it.get("bjdongCd"))
    gb = PLAT_TO_PNU.get(_text(it.get("platGbCd")))
    bun, ji = _text(it.get("bun")).zfill(4), _text(it.get("ji")).zfill(4)
    if gb is None or len(sgg) != 5 or len(bjd) != 5 or not (bun + ji).isdigit() or len(bun + ji) != 8:
        return None
    return sgg + bjd + gb + bun + ji


def pnu_of_building_id(bd_mgt_sn) -> str | None:
    s = _text(bd_mgt_sn)
    return s[:19] if len(s) >= 19 and s[:19].isdigit() else None


@dataclass(frozen=True)
class Record:
    order: int  # 파일 안 순서 (동률 깨기용, 결정적)
    pnu: str
    dong: str
    dong_name: str
    height: float
    floors: int
    use: str
    arch_area: float
    main: bool
    underground_floors: int = 0
    name: str = ""
    etc_use: str = ""
    households: int = 0  # 세대수 — 공동주택 창 간격 (ADR-0019)

    def height_ok(self) -> bool:
        if not (0 < self.height <= MAX_HEIGHT_M):
            return False
        return self.floors <= 0 or STOREY_M[0] <= self.height / self.floors <= STOREY_M[1]


@dataclass(frozen=True)
class Match:
    record: Record
    method: str  # dong-name | building-name | parcel-1to1 | area
    exact: bool
    area_ratio: float | None

    def describe(self) -> str:
        what = {"dong-name": "같은 필지·같은 동 명칭",
                "building-name": "같은 필지에서 이름이 같은 건물",
                "parcel-1to1": "같은 필지의 하나뿐인 건물",
                "area": "같은 필지에서 건축면적이 가장 비슷한 건물"}[self.method]
        if self.area_ratio is not None and self.method == "area":
            what += f"(면적비 {self.area_ratio:.2f})"
        return f"건축물대장 표제부 — {what}로 연결"


@dataclass
class RegisterIndex:
    by_pnu: dict[str, list[Record]] = field(default_factory=dict)
    file_hashes: dict[str, str] = field(default_factory=dict)
    alias: dict[str, str] = field(default_factory=dict)  # 대장이 없는 법정동 코드 → 대신 찾을 코드
    files: list[dict] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {
        "candidates": 0, "codeAliased": 0, "dong-name": 0, "building-name": 0, "parcel-1to1": 0, "area": 0, "noParcel": 0, "unmatched": 0})

    def __bool__(self) -> bool:
        return bool(self.by_pnu)

    def match(self, items: list[tuple]) -> dict[str, Match]:
        """items: (열쇠, PNU, 동 명칭, 도형 면적 m²[, 건물 이름]). 같은 입력이면 같은 결과(열쇠·파일 순서로 정렬)."""
        groups: dict[str, list[tuple[str, str, float, str]]] = {}
        for it in items:
            key, pnu, dong_name, area = it[:4]
            bld_name = it[4] if len(it) > 4 else ""
            self.counts["candidates"] += 1
            if pnu and pnu[:10] in self.alias:
                pnu = self.alias[pnu[:10]] + pnu[10:]
                self.counts["codeAliased"] += 1
            if not pnu or pnu not in self.by_pnu:
                self.counts["noParcel"] += 1
                continue
            groups.setdefault(pnu, []).append((key, norm_dong(dong_name), area, norm_name(bld_name)))
        out: dict[str, Match] = {}
        for pnu in sorted(groups):
            feats = sorted(groups[pnu])
            recs = list(self.by_pnu[pnu])
            taken: set[int] = set()
            # 1. 동 명칭
            for key, dn, _area, _nm in feats:
                if not dn:
                    continue
                same = [r for r in recs if r.dong == dn]
                if len(same) == 1 and same[0].order not in taken:
                    out[key] = Match(same[0], "dong-name", True, None)
                    taken.add(same[0].order)
            # 1-2. 건물 이름: 필지 안 도형·대장 양쪽에서 그 이름이 하나뿐일 때만 (남은 것 기준이 아니라 필지 전체 기준).
            #      대장 동 명칭이 다른 이름이면 건물명은 단지·학교 이름이다(부속 건물 대장). 면적은 필지 1:1과 같은 한도
            f_names = [nm for *_, nm in feats if nm]
            r_names = [norm_name(r.name) for r in recs]
            for key, _dn, area, nm in feats:
                if not nm or key in out or f_names.count(nm) != 1 or r_names.count(nm) != 1:
                    continue
                r = recs[r_names.index(nm)]
                own = norm_name(r.dong_name)
                ratio = _ratio(area, r.arch_area)
                if r.order in taken or (own and own != nm) or (ratio is not None and ratio > ONE_TO_ONE_MAX_RATIO):
                    continue
                out[key] = Match(r, "building-name", True, None if ratio is None else round(ratio, 3))
                taken.add(r.order)
            left_f = [f for f in feats if f[0] not in out]
            left_r = [r for r in recs if r.order not in taken]
            # 2. 필지 1:1
            if len(left_f) == 1 and len(left_r) == 1:
                key, _dn, area, _nm = left_f[0]
                r = left_r[0]
                ratio = _ratio(area, r.arch_area)
                if ratio is None or ratio <= ONE_TO_ONE_MAX_RATIO:
                    out[key] = Match(r, "parcel-1to1", True, ratio)
                    left_f, left_r = [], []
            # 3. 건축면적 대조
            pairs = []
            for key, _dn, area, _nm in left_f:
                for r in left_r:
                    ratio = _ratio(area, r.arch_area)
                    if ratio is not None and ratio <= AREA_MAX_RATIO:
                        pairs.append((ratio, key, r.order, r))
            pairs.sort(key=lambda p: p[:3])
            for ratio, key, order, r in pairs:
                if key in out or order in taken:
                    continue
                out[key] = Match(r, "area", False, round(ratio, 3))
                taken.add(order)
        for m in out.values():
            self.counts[m.method] += 1
        self.counts["unmatched"] = self.counts["candidates"] - self.counts["noParcel"] - len(out)
        return out

    def report(self) -> dict:
        return {"algorithm": ALGORITHM, "source": SOURCE_ID, "files": self.files, "codeAlias": dict(self.alias),
                "match": dict(self.counts)}


def _ratio(a: float, b: float) -> float | None:
    if a <= 0 or b <= 0:
        return None
    return max(a / b, b / a)


def _records(items: list[dict]) -> list[Record]:
    out = []
    for i, it in enumerate(items):
        pnu = pnu_of_record(it)
        if pnu is None:
            continue
        out.append(Record(
            order=i,
            pnu=pnu,
            dong=norm_dong(it.get("dongNm")),
            dong_name=_text(it.get("dongNm")),
            height=round(_num(it.get("heit")), 2),
            floors=int(_num(it.get("grndFlrCnt"))),
            use=_text(it.get("mainPurpsCdNm")),
            arch_area=_num(it.get("archArea")),
            main=_text(it.get("mainAtchGbCd")) != "1",
            underground_floors=int(_num(it.get("ugrndFlrCnt"))),
            name=_text(it.get("bldNm")),
            etc_use=_text(it.get("etcPurps")),
            households=int(_num(it.get("hhldCnt"))),
        ))
    return out


class BuildingRegister:
    """원자료의 동별 building-register 폴더를 조회한 법정동 코드(10자리)로 찾는다."""

    def __init__(self, raw_root: Path):
        self.dirs: dict[str, Path] = {}
        self.ids: dict[str, str] = {}  # 법정동 코드 → 받은 동의 지역 ID (입력 해시 이름, 폴더 위치와 무관)
        for rid, d in find_raw(raw_root, REGISTER_DIR):
            if not (d / "title.json").exists():
                continue
            q = json.loads((d / "manifest.json").read_text(encoding="utf-8")).get("query", {})
            code = _text(q.get("sigunguCd")) + _text(q.get("bjdongCd"))
            if len(code) == 10 and code not in self.dirs:
                self.dirs[code] = d
                self.ids[code] = rid

    def load(self, codes, fallback: str | None = None) -> RegisterIndex:
        """codes: 건물관리번호의 법정동 코드(10자리). fallback: 제작하는 동의 코드(10자리)."""
        idx = RegisterIndex()
        codes = set(codes)
        if fallback in self.dirs:
            idx.alias = {c: fallback for c in sorted(codes - set(self.dirs))}
            codes.add(fallback)
        for code in sorted(codes & set(self.dirs)):
            d = self.dirs[code]
            title = d / "title.json"
            manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            items = json.loads(title.read_text(encoding="utf-8")).get("items", [])
            recs = _records(items)
            for r in recs:
                idx.by_pnu.setdefault(r.pnu, []).append(r)
            name = f"{REGISTER_DIR}/{self.ids[code]}/title.json"
            idx.file_hashes[name] = sha256_file(title)
            idx.files.append({"name": name, "code": code, "rows": len(items), "linkable": len(recs),
                              "totalCount": manifest.get("totalCount"), "fetchedAt": manifest.get("fetchedAt"),
                              "fetchErrors": len(manifest.get("errors") or [])})
        return idx


def codes_of_buildings(features, id_fields=("bd_mgt_sn",)) -> set[str]:
    out = set()
    for f in features:
        for k in id_fields:
            pnu = pnu_of_building_id(f.props.get(k))
            if pnu:
                out.add(pnu[:10])
                break
    return out
