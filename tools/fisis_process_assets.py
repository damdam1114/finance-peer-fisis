"""FISIS 캐피탈 부문별 자산현황 raw → processed (리스렌탈 109 / 할부금융 108)

capital/raw/202303_202606_108_109/ 를 읽어 capital/processed/규모/ 에 두 파일을 만든다. raw 는 수정하지 않는다.
    리스렌탈_십억원.csv   SK/ST/SN109 : A, A1, A2, A3, A4, A5, A6
    할부금융_십억원.csv   SK/ST108    : A, A1, A2, A21, A4, A5

양식 예외(지시): 분기말 열을 모두 남기고(202303~202606) Gap 열을 두지 않는다.
행 순서: KB 최상단 → 2026.6말 렌탈자산(A6) 내림차순. 할부금융 표도 같은 순서(해당 회사만).
단위: 원 → 십억원. 음수 △, 값이 없으면 '없음'. 이상치는 고치지 않는다.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW = REPO_ROOT / "capital" / "raw" / "202303_202606_108_109"
OUT = REPO_ROOT / "capital" / "processed" / "규모"
BILLION = 1_000_000_000
LATEST = "202606"

COMPANIES = [  # (이름, financeCd, list prefix)
    ("KB캐피탈", "0010250", "SK"), ("신한캐피탈", "0010238", "SK"), ("현대캐피탈", "0010271", "ST"),
    ("하나캐피탈", "0010268", "ST"), ("우리금융캐피탈", "0010255", "ST"), ("메리츠캐피탈", "0013202", "ST"),
    ("JB우리캐피탈", "0010267", "ST"), ("롯데캐피탈", "0010259", "ST"), ("NH농협캐피탈", "0011797", "ST"),
    ("BNK캐피탈", "0012452", "SK"), ("iM캐피탈", "0012303", "SK"), ("IBK캐피탈", "0010741", "SN"),
]
A1_NOTE = ("FISIS 원본 부호 그대로. 회사마다 계(A)=구성합−A1(KB·현대·하나·우리금융 등) 또는 +A1(메리츠·JB우리·iM)이며 "
           "NH농협은 어느 식도 불성립. 사용 전 확인(capital/processed/README.md 주의 12·13)")
SPEC_109 = [("A", "리스자산 계", "표시 항목 외에 A7 기타·A8 연불판매미수금 등이 있어 표시 항목 합과 다름(raw 참조)"),
            ("A1", "(대손충당금 등)", A1_NOTE),
            ("A2", "운용리스자산", ""), ("A3", "금융리스자산", ""), ("A4", "해지리스자산", ""),
            ("A5", "선급리스자산", ""),
            ("A6", "렌탈자산", "운용리스자산(A2)과 별도 구성 항목(합계 검증으로 확인). 리스·렌탈 분리는 FISIS 109에서만 가능")]
SPEC_108 = [("A", "할부금융자산 계", "표시 항목 외에 A3 주택할부금융·A22·A23이 있어 표시 항목 합과 다름(raw 참조)"),
            ("A1", "(대손충당금 등)", A1_NOTE),
            ("A2", "내구재할부금융", ""), ("A21", "  내구재할부금융_자동차할부금융", ""),
            ("A4", "기계류할부금융", ""), ("A5", "기타", "")]


def load(list_no: str, cd: str):
    p = RAW / f"{list_no}_{cd}.json"
    if not p.exists():
        return None, []
    d = json.loads(p.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    qs = set()
    for r in d["rows"]:
        out.setdefault(r["account_cd"], {})[r["base_month"]] = r.get("a")
        qs.add(r["base_month"])
    return out, sorted(qs)


def fmt(v, dec):
    if v in (None, ""):
        return "없음"
    f = float(v) / BILLION
    s = f"{abs(f):,.{dec}f}"
    return ("△" + s) if f < 0 else s


def order(data109):
    def key(c):
        a6 = (data109.get(c[1], {}) or {}).get("A6", {}).get(LATEST)
        return -(float(a6) if a6 not in (None, "") else -1e30)
    others = sorted(COMPANIES[1:], key=key)
    return [COMPANIES[0]] + others


def build(tbl: str, spec, order_list, path: Path):
    quarters = None
    rows_raw = []
    tiny = 0
    for nm, cd, pfx in order_list:
        acc, qs = load(f"{pfx}{tbl}", cd)
        if acc is None:
            continue
        quarters = quarters or qs
        for a, label, note in spec:
            series = acc.get(a, {})
            rows_raw.append((nm, cd, f"{pfx}{tbl}", label, series, note))
            for v in series.values():
                if v not in (None, "") and v != "0" and 0 < abs(float(v)) / BILLION < 0.05:
                    tiny += 1
    dec = 2 if tiny else 1
    header = ["회사명", "financeCd", "list_no", "항목", *quarters, "비고"]
    OUT.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for nm, cd, ln, label, series, note in rows_raw:
            w.writerow([nm, cd, ln, label, *[fmt(series.get(q), dec) for q in quarters], note])
    print(f"저장: {path.relative_to(REPO_ROOT)} ({len(rows_raw)}행, 분기 {len(quarters)}개, 소수 {dec}자리)")
    return rows_raw, quarters


def anomalies(rows_raw, quarters):
    """분기 간 급변(±40% 이상, 직전 값 ≥ 100억원)과 공란을 출력만 한다(수정하지 않음)."""
    out = []
    for nm, cd, ln, label, series, note in rows_raw:
        prev = None
        blanks = [q for q in quarters if series.get(q) in (None, "")]
        if blanks and len(blanks) < len(quarters):
            out.append((nm, ln, label.strip(), "일부 분기 공란", ",".join(blanks)))
        for q in quarters:
            v = series.get(q)
            if v in (None, ""):
                continue
            v = float(v)
            if prev is not None and abs(prev) >= 10 * 1e9 and abs(v - prev) / abs(prev) >= 0.4:
                out.append((nm, ln, label.strip(), f"{q} 급변", f"{prev/BILLION:,.1f}→{v/BILLION:,.1f}"))
            prev = v
    return out


def main():
    data109 = {cd: load(f"{pfx}109", cd)[0] for _, cd, pfx in COMPANIES}
    order_list = order(data109)
    print("회사 순서:", [c[0] for c in order_list])
    r109, q = build("109", SPEC_109, order_list, OUT / "리스렌탈_십억원.csv")
    order108 = [c for c in order_list if c[2] in ("SK", "ST") and c[0] in {"KB캐피탈", "신한캐피탈", "현대캐피탈", "하나캐피탈", "우리금융캐피탈", "메리츠캐피탈"}]
    r108, q8 = build("108", SPEC_108, order108, OUT / "할부금융_십억원.csv")
    print("--- 이상 징후(수정하지 않음)")
    for x in anomalies(r109, q) + anomalies(r108, q8):
        print("  ", *x)


if __name__ == "__main__":
    main()
