"""DART raw → processed (캐피탈 비교 6개사)

capital/dart/raw/ 를 읽어 capital/dart/processed/ 에 두 파일을 만든다. raw 는 수정하지 않는다.
    공시목록.csv        정기공시(사업·반기·분기보고서) 목록 + DART 뷰어 링크
    재무요약_연결_십억원.csv  연결재무제표(CFS) 핵심 계정 (원 → 십억원)
    재무요약_별도_십억원.csv  별도재무제표(OFS) 핵심 계정 — FISIS 캐피탈 통계와 같은 별도 기준

기간 규칙
    FY23/FY24/FY25 : 사업보고서(11011) 당기 금액 (손익은 연간, 재무상태는 기말)
    25.6월·26.6월  : 반기보고서(11012) — 손익은 '누적(6개월)', 재무상태는 6월말
    25.9월·26.9월  : 3분기보고서(11014) — 손익은 '누적(9개월)', 재무상태는 9월말
    Gap            : 26.9월 − 25.9월 (같은 누적 구간 비교. FISIS 표준의 '25.6월 대비'와 다름)
손익 누적값은 CIS/IS 행의 thstrm_add_amount(누적)를 쓰고, 없으면 thstrm_amount를 쓴다.
값이 없으면 '없음'. 음수는 △. 단위 십억원. 비율은 만들지 않는다(엑셀 수식으로 산출).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW = REPO_ROOT / "capital" / "dart" / "raw"
OUT = REPO_ROOT / "capital" / "dart" / "processed"
BILLION = 1_000_000_000

COMPANIES = {
    "00161408": "KB캐피탈",
    "00137456": "신한캐피탈",
    "00208514": "현대캐피탈",
    "00152932": "하나캐피탈",
    "00209443": "우리금융캐피탈",
    "00933504": "메리츠캐피탈",
}
SELF = "00161408"

# (표시명, 구분, account_id 후보들)
ITEMS = [
    ("자산총계", "BS", ["ifrs-full_Assets"]),
    ("부채총계", "BS", ["ifrs-full_Liabilities"]),
    ("자본총계", "BS", ["ifrs-full_Equity"]),
    ("이자수익", "PL", ["ifrs-full_RevenueFromInterest"]),
    ("이자비용", "PL", ["ifrs-full_InterestExpense"]),
    ("순이자이익", "PL", ["ifrs-full_InterestRevenueExpense"]),
    ("순수수료이익", "PL", ["ifrs-full_FeeAndCommissionIncomeExpense"]),
    ("일반관리비(판관비)", "PL", ["ifrs-full_SellingGeneralAndAdministrativeExpense"]),
    ("신용손실 손상차손(대손비용)", "PL", [
        "ifrs-full_AdditionalAllowanceRecognisedInProfitOrLossAllowanceAccountForCreditLossesOfFinancialAssets"]),
    ("영업이익", "PL", ["ifrs-full_ProfitLossFromOperatingActivities", "dart_OperatingIncomeLoss"]),
    ("법인세차감전순이익", "PL", ["ifrs-full_ProfitLossBeforeTax"]),
    ("당기순이익", "PL", ["ifrs-full_ProfitLoss"]),
    ("지배기업 순이익", "PL", ["ifrs-full_ProfitLossAttributableToOwnersOfParent"]),
]

# (열 이름, 연도, reprt_code)
PERIODS = [
    ("FY23", 2023, "11011"), ("FY24", 2024, "11011"), ("FY25", 2025, "11011"),
    ("25.6월", 2025, "11012"), ("25.9월", 2025, "11014"),
    ("26.6월", 2026, "11012"), ("26.9월", 2026, "11014"),
]


def load_fin(cd: str, year: int, rc: str, fs: str):
    """fs: 'CFS'(연결) 또는 'OFS'(별도). 한쪽이 없다고 다른 쪽으로 대체하지 않는다."""
    p = RAW / "fin" / f"{cd}_{year}_{rc}_{fs}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def to_num(v):
    if v in (None, "", "-"):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def pick(doc, kind: str, ids: list[str], rc: str):
    if doc is None:
        return None
    for r in doc["rows"]:
        if r["account_id"] not in ids:
            continue
        if kind == "BS" and r["sj_div"] == "BS":
            return to_num(r.get("thstrm_amount"))
        if kind == "PL" and r["sj_div"] in ("IS", "CIS"):
            if rc in ("11012", "11014"):  # 반기·3분기: 누적 금액
                v = to_num(r.get("thstrm_add_amount"))
                return v if v is not None else to_num(r.get("thstrm_amount"))
            return to_num(r.get("thstrm_amount"))
    return None


def fmt(v):
    if v is None:
        return "없음"
    f = v / BILLION
    return ("△" + f"{abs(f):,.1f}") if f < 0 else f"{f:,.1f}"


def gap(b, l):
    if b is None or l is None:
        return "없음", "없음"
    d = (l - b) / BILLION
    g = ("△" + f"{abs(d):,.1f}") if d < 0 else f"{d:,.1f}"
    if b <= 0:
        return g, "N/A(기준≤0)"
    p = d / (b / BILLION) * 100
    return g, (("△" + f"{abs(p):.1f}") if p < 0 else f"{p:.1f}")


def build_fin(fs: str):
    fs_label = "연결" if fs == "CFS" else "별도"
    cache = {(cd, y, rc): load_fin(cd, y, rc, fs) for cd in COMPANIES for _, y, rc in PERIODS}
    size = {cd: pick(cache[(cd, 2026, "11014")], "BS", ["ifrs-full_Assets"], "11014") or -1 for cd in COMPANIES}
    order = [SELF] + sorted((c for c in COMPANIES if c != SELF), key=lambda c: size[c], reverse=True)
    header = ["회사명", "corp_code", "항목", *[p[0] for p in PERIODS], "Gap금액(26.9−25.9)", "Gap%", "비고"]
    rows = []
    for cd in order:
        for label, kind, ids in ITEMS:
            vals = [pick(cache[(cd, y, rc)], kind, ids, rc) for _, y, rc in PERIODS]
            ga, gp = gap(vals[4], vals[6])
            note = "기말 잔액" if kind == "BS" else "손익: FY=연간, 반기·3분기=누적"
            shown = label
            note2 = f"{fs_label} 기준. {note}"
            if fs == "CFS" and label == "당기순이익":
                shown = "당기순이익(비지배지분 포함)"
                note2 += ". 연결 순이익은 아래 '지배기업 순이익'을 기준으로 본다"
            if fs == "CFS" and label == "지배기업 순이익":
                shown = "지배기업 순이익(연결 기준 순이익)"
                note2 += ". 지배기업 소유주지분 귀속 순이익(비지배지분 제외). 신한·우리금융·메리츠는 해당 계정이 연결 손익계산서에 없어 '없음'"
            rows.append([COMPANIES[cd], cd, shown, *[fmt(v) for v in vals], ga, gp, note2])
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"재무요약_{fs_label}_십억원.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    miss = sum(1 for r in rows if "없음" in r[3:12])
    print(f"저장: {path.relative_to(REPO_ROOT)} ({len(rows)}행, 값 없음 포함 행 {miss})")


def build_list():
    rows = []
    for cd, nm in COMPANIES.items():
        p = RAW / "list" / f"{cd}.json"
        if not p.exists():
            continue
        for r in json.loads(p.read_text(encoding="utf-8"))["rows"]:
            rows.append([nm, cd, r["report_nm"].strip(), r["rcept_dt"], r["rcept_no"],
                         f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r['rcept_no']}"])
    rows.sort(key=lambda r: (list(COMPANIES.values()).index(r[0]), r[3]), reverse=False)
    path = OUT / "공시목록.csv"
    OUT.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["회사명", "corp_code", "보고서명", "접수일", "접수번호", "DART 뷰어"])
        w.writerows(rows)
    print(f"저장: {path.relative_to(REPO_ROOT)} ({len(rows)}행)")


if __name__ == "__main__":
    build_fin("CFS")   # 재무요약_연결_십억원.csv
    build_fin("OFS")   # 재무요약_별도_십억원.csv  (FISIS와 같은 별도 기준)
    build_list()
