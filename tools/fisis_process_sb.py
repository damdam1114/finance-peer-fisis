"""FISIS raw → processed 가공 (저축은행 동종사 비교)

savings-bank/raw/202303_202606/ 의 JSON을 읽어 표양식 표준(shared/table_format.md)에 맞춘
processed/*.csv 를 생성한다. raw 는 수정하지 않는다.

시점 매핑:
    FY23=202312  FY24=202412  FY25=202512  25.6월=202506  26최신월=202606
    Gap = 26최신월 - 25.6월

- 비율 지표: FISIS 공시비율(%) 그대로 → Gap은 %p 1열.
- 금액 지표: 원 → 십억원(÷1e9) → Gap금액 + Gap% 2열.
- 연 1회(Y)만 제공되는 통계표(SE010 수익성)는 분기·반기 시점이 '없음'.
- 값이 없으면 '없음'(임의 생성 금지). 음수는 △. % 기호 생략.
- 비율은 공시비율(참고)이며 자체 재계산하지 않는다.

사용:
    python3 tools/fisis_process_sb.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SECTOR = "savings-bank"
RAW_DIR = REPO_ROOT / SECTOR / "raw" / "202303_202606"
OUT_DIR = REPO_ROOT / SECTOR / "processed"

PERIODS = [
    ("FY23", "202312"),
    ("FY24", "202412"),
    ("FY25", "202512"),
    ("25.6월", "202506"),
    ("26최신월", "202606"),
]
GAP_BASE, GAP_LATEST = "202506", "202606"

COMPANIES = {
    "0013127": "KB저축은행",
    "0010370": "SBI저축은행",
    "0013351": "OK저축은행",
    "0013350": "웰컴저축은행",
    "0010471": "페퍼저축은행",
    "0010537": "한국투자저축은행",
    "0013313": "신한저축은행",
}
SELF_CD = "0013127"
BILLION = 1_000_000_000


def load(table: str, cd: str) -> dict:
    path = RAW_DIR / f"{table}_{cd}.json"
    if not path.exists():
        return {}
    d = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    for r in d["rows"]:
        out.setdefault(r["account_cd"], {})[r["base_month"]] = r.get("a")
    return out


def blank(v) -> bool:
    return v is None or v == ""


def fmt_ratio(v):
    if blank(v):
        return "없음"
    f = float(v)
    return ("△" + f"{abs(f):g}") if f < 0 else f"{f:g}"


def fmt_amt(v):
    if blank(v):
        return "없음"
    f = float(v) / BILLION
    return ("△" + f"{abs(f):,.1f}") if f < 0 else f"{f:,.1f}"


def gap_pp(b, l):
    if blank(b) or blank(l):
        return "없음"
    d = float(l) - float(b)
    return ("△" + f"{abs(d):.2f}") if d < 0 else f"{d:.2f}"


def gap_amt(b, l):
    if blank(b) or blank(l):
        return "없음", "없음"
    bb, ll = float(b) / BILLION, float(l) / BILLION
    d = ll - bb
    g = ("△" + f"{abs(d):,.1f}") if d < 0 else f"{d:,.1f}"
    if bb <= 0:
        return g, "N/A(기준≤0)"
    p = d / bb * 100
    return g, (("△" + f"{abs(p):.1f}") if p < 0 else f"{p:.1f}")


def order_companies():
    """KB 최상단 → 총자산 평잔(SE010 A, FY25) 내림차순."""
    size = {}
    for cd in COMPANIES:
        v = load("SE010", cd).get("A", {}).get("202512")
        size[cd] = float(v) if v else -1
    others = sorted((c for c in COMPANIES if c != SELF_CD), key=lambda c: size[c], reverse=True)
    return [SELF_CD] + others


def build(path: Path, order, spec, kind: str):
    """spec: (table, account_cd, 항목명, 비고)"""
    if kind == "ratio":
        header = ["회사명", "financeCd", "항목", *[p[0] for p in PERIODS], "Gap(%p)", "비고"]
    else:
        header = ["회사명", "financeCd", "항목", *[p[0] for p in PERIODS], "Gap금액", "Gap%", "비고"]
    rows = []
    for cd in order:
        for table, acct, label, note in spec:
            s = load(table, cd).get(acct, {})
            if kind == "ratio":
                vals = [fmt_ratio(s.get(bm)) for _, bm in PERIODS]
                rows.append([COMPANIES[cd], cd, label, *vals, gap_pp(s.get(GAP_BASE), s.get(GAP_LATEST)), note])
            else:
                vals = [fmt_amt(s.get(bm)) for _, bm in PERIODS]
                ga, gp = gap_amt(s.get(GAP_BASE), s.get(GAP_LATEST))
                rows.append([COMPANIES[cd], cd, label, *vals, ga, gp, note])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"저장: {path.relative_to(REPO_ROOT)} ({len(rows)}행)")


def main():
    order = order_companies()
    print("회사 순서(KB→FY25 총자산 평잔순):", [COMPANIES[c] for c in order])
    ANNUAL = "연 1회(Y)만 제공 — 분기·반기 시점 없음"

    build(OUT_DIR / "수익성" / "수익성_공시비율.csv", order, [
        ("SE010", "C", "ROA(공시,%)", ANNUAL),
        ("SE010", "D", "ROE(공시,%)", ANNUAL),
        ("SE010", "E", "총자산경비율(공시,%)", ANNUAL),
        ("SE010", "F", "수지비율(공시,%)", ANNUAL),
    ], "ratio")
    build(OUT_DIR / "수익성" / "규모참고_십억원.csv", order, [
        ("SE010", "A", "총자산 평잔(십억원)", "평잔. " + ANNUAL),
        ("SE010", "B", "자기자본 평잔(십억원)", "평잔. " + ANNUAL),
        ("SE010", "C1", "당기순이익(십억원)", "연간 실적. " + ANNUAL),
        ("SE010", "E1", "판매비와 일반관리비(십억원)", "연간 실적. " + ANNUAL),
    ], "amount")

    YTD = "당해연도 누적(YTD): FY=연간, 25.6월·26최신월=상반기 누적. 연환산 아님"
    build(OUT_DIR / "수익성" / "손익현황_십억원.csv", order, [
        ("SE033", "A", "당기순손익(누적, 십억원)", YTD),
        ("SE033", "A1", "이자손익(누적, 십억원)", YTD),
        ("SE033", "A2", "유가증권관련손익(누적, 십억원)", YTD + ". 배당금수익 포함"),
        ("SE033", "A3", "수수료손익(누적, 십억원)", YTD),
        ("SE033", "A4", "기타영업손익(누적, 십억원)", YTD),
        ("SE033", "A5", "대손충당금 전입액(누적, 십억원)", YTD + ". 비용 항목이 양(+)으로 표기됨(FISIS 원본 부호 그대로)"),
        ("SE033", "A6", "기타(판관비·영업외손익 등, 누적, 십억원)", YTD),
    ], "amount")

    build(OUT_DIR / "건전성" / "건전성_공시비율.csv", order, [
        ("SE008", "A4", "고정이하여신비율(공시,%)", "여신건전성표(SE008)"),
        ("SE019", "C", "연체율(공시,%)", "자산건전성표(SE019)"),
        ("SE019", "B", "순고정이하여신비율(공시,%)", "자산건전성표(SE019)"),
        ("SE008", "A7", "대손충당금적립비율(총여신대비,공시,%)", "프리뷰 표준 정의(총여신 대비)"),
        ("SE008", "A8", "대손충당금적립비율(요적립액대비,공시,%)", "참고"),
        ("SE008", "A9", "대손충당금적립비율(고정이하여신대비,공시,%)", "참고"),
        ("SE018", "A", "BIS기준 자기자본비율(공시,%)", "자본적정성(SE018)"),
        ("SE018", "B", "단순자기자본비율(공시,%)", "자본적정성(SE018)"),
    ], "ratio")
    build(OUT_DIR / "건전성" / "규모참고_십억원.csv", order, [
        ("SE008", "A1", "총여신(십억원)", "저량/기말"),
        ("SE008", "A3", "고정이하분류여신(십억원)", "저량/기말"),
        ("SE008", "A6", "대손충당금 적립잔액(십억원)", "저량/기말"),
        ("SE019", "C1", "연체금액(십억원)", "저량/기말"),
    ], "amount")

    build(OUT_DIR / "자금조달" / "유동성_공시비율.csv", order, [
        ("SE011", "A", "유동성비율(공시,%)", "유동성표(SE011). 실가용 자금비율·유형자산비율은 FISIS가 값을 반환하지 않아 제외"),
    ], "ratio")
    build(OUT_DIR / "자금조달" / "규모참고_십억원.csv", order, [
        ("SE028", "A1", "예수금(십억원)", "저량/기말"),
        ("SE028", "A14", "정기예금(십억원)", "저량/기말. 정기예금 비중 = 이 행 ÷ 예수금(엑셀 수식으로 산출)"),
        ("SE029", "A", "차입부채(십억원)", "저량/기말"),
        ("SE011", "A1", "유동성자산(십억원)", "저량/기말"),
        ("SE011", "A2", "유동성부채(십억원)", "저량/기말"),
        ("SE027", "A1", "대출금(십억원)", "저량/기말. 예대율 블록(분자) — 예대율 = 대출금 ÷ 예수금, 엑셀 수식으로 산출. 예대율 정의는 통일경영공시와 대조 필요"),
    ], "amount")

    build(OUT_DIR / "대출구성" / "대출구성_십억원.csv", order, [
        ("SE020", "D", "용도별 대출 합계(십억원)", "저량/기말"),
        ("SE020", "A", "기업자금 대출(십억원)", "저량/기말"),
        ("SE020", "A1", "  중소기업(십억원)", "저량/기말"),
        ("SE020", "A2", "  대기업(십억원)", "저량/기말"),
        ("SE020", "B", "가계자금 대출(십억원)", "저량/기말. 가계 비중 = 이 행 ÷ 합계(엑셀 수식으로 산출)"),
        ("SE020", "C", "공공 및 기타자금 대출(십억원)", "저량/기말"),
        ("SE036", "A", "기업대출금 계(업종별, 십억원)", "저량/기말"),
        ("SE036", "A1", "  제조업(십억원)", "저량/기말"),
        ("SE036", "A2", "  건설업(십억원)", "저량/기말"),
        ("SE036", "A3", "  도매 및 소매업(십억원)", "저량/기말"),
        ("SE036", "A4", "  운수 및 창고업(십억원)", "저량/기말"),
        ("SE036", "A5", "  숙박 및 음식점업(십억원)", "저량/기말"),
        ("SE036", "A6", "  부동산업(십억원)", "저량/기말"),
        ("SE036", "A7", "  기타(십억원)", "저량/기말"),
    ], "amount")

    build(OUT_DIR / "규모" / "재무상태_십억원.csv", order, [
        ("SE003", "A", "자산총계(십억원)", "저량/기말"),
        ("SE003", "A1", "현금 및 예치금(십억원)", "저량/기말"),
        ("SE003", "A2", "유가증권(십억원)", "저량/기말"),
        ("SE003", "A3", "대출채권(십억원)", "저량/기말. FISIS 요약재무상태표의 '대출채권' 계정(대출금 총액과 다름)"),
        ("SE004", "A1", "부채총계(십억원)", "저량/기말"),
        ("SE004", "A2", "자본총계(십억원)", "저량/기말"),
    ], "amount")


if __name__ == "__main__":
    main()
