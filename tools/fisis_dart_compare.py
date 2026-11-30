"""FISIS 캐피탈 수치 ↔ DART 재무제표(별도·연결) 대조

FISIS 캐피탈 통계(capital/raw)와 DART(capital/dart/raw)를 같은 회사·시점으로 맞춰 비율을 낸다.
결과: capital/dart/processed/FISIS_DART_대조.csv

비교 항목 (FISIS 009 수익성표 기준)
  세전이익   : FISIS (B 세전수익 − C 세전비용)  vs DART ProfitLossBeforeTax        [FY23·FY24·FY25]
  당기순이익 : FISIS E                          vs DART ProfitLoss                  [FY, 25.6월·26.6월은 반기누적×2(연환산 가정)]
  자본 평잔  : FISIS I                          vs DART 자본총계 (전년말+당년말)/2   [FY24·FY25]
  총자산 평잔: FISIS A                          vs DART 자산총계 (전년말+당년말)/2   [FY24·FY25]
판정: FISIS/DART 비율이 1±0.5% 이내 '일치', ±5% 이내 '근접', 그 밖은 '차이'.
평잔은 기말 평균과 정의가 달라 '근접'이면 정상으로 본다.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CAP = REPO_ROOT / "capital"
OUT = CAP / "dart" / "processed" / "FISIS_DART_대조.csv"
B = 1e9

CO = {  # 이름: (FISIS cd, FISIS prefix, DART corp_code)
    "KB캐피탈": ("0010250", "SK", "00161408"), "신한캐피탈": ("0010238", "SK", "00137456"),
    "현대캐피탈": ("0010271", "ST", "00208514"), "하나캐피탈": ("0010268", "ST", "00152932"),
    "우리금융캐피탈": ("0010255", "ST", "00209443"), "메리츠캐피탈": ("0013202", "ST", "00933504"),
}


def fisis(prefix: str, num: str, cd: str) -> dict:
    out: dict[str, dict[str, str]] = {}
    for sub in ("raw/202303_202606", "raw/202606_202606"):
        p = CAP / sub / f"{prefix}{num}_{cd}.json"
        if p.exists():
            for r in json.loads(p.read_text(encoding="utf-8"))["rows"]:
                out.setdefault(r["account_cd"], {})[r["base_month"]] = r.get("a")
    return out


def dart_rows(cd, y, rc, fs):
    p = CAP / "dart" / "raw" / "fin" / f"{cd}_{y}_{rc}_{fs}.json"
    return json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else None


def amt(rows, aid, kinds, rc, ytd):
    if rows is None:
        return None
    for r in rows:
        if r["account_id"] == aid and r["sj_div"] in kinds:
            v = r.get("thstrm_add_amount") if (ytd and rc in ("11012", "11014") and r.get("thstrm_add_amount")) else r.get("thstrm_amount")
            try:
                return float(str(v).replace(",", ""))
            except (TypeError, ValueError):
                return None
    return None


def pl(cd, y, rc, fs, aid):
    return amt(dart_rows(cd, y, rc, fs), aid, ("CIS", "IS"), rc, True)


def bs(cd, y, fs, aid):
    return amt(dart_rows(cd, y, "11011", fs), aid, ("BS",), "11011", False)


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fmt(v):
    if v is None:
        return "없음"
    f = v / B
    return ("△" + f"{abs(f):,.1f}") if f < 0 else f"{f:,.1f}"


def judge(r):
    if r is None:
        return "비교불가"
    d = abs(r - 1)
    return "일치" if d <= 0.005 else ("근접" if d <= 0.05 else "차이")


def main():
    rows = []

    def add(nm, item, per, fv, o, c, note=""):
        ro = (fv / o) if (fv is not None and o not in (None, 0)) else None
        rc_ = (fv / c) if (fv is not None and c not in (None, 0)) else None
        rows.append([nm, item, per, fmt(fv), fmt(o), fmt(c),
                     "없음" if ro is None else f"{ro:.3f}", "없음" if rc_ is None else f"{rc_:.3f}",
                     judge(ro), judge(rc_), note])

    for nm, (fc, pf, dc) in CO.items():
        F = fisis(pf, "009", fc)
        g = lambda k, bm: num(F.get(k, {}).get(bm))
        for lab, bm, y in [("FY23", "202312", 2023), ("FY24", "202412", 2024), ("FY25", "202512", 2025)]:
            b, c = g("B", bm), g("C", bm)
            add(nm, "세전이익", lab, (b - c) if b is not None and c is not None else None,
                pl(dc, y, "11011", "OFS", "ifrs-full_ProfitLossBeforeTax"),
                pl(dc, y, "11011", "CFS", "ifrs-full_ProfitLossBeforeTax"), "FISIS = B 세전수익 − C 세전비용")
        for lab, bm, y, rc, mult in [("FY23", "202312", 2023, "11011", 1), ("FY24", "202412", 2024, "11011", 1),
                                     ("FY25", "202512", 2025, "11011", 1), ("25.6월", "202506", 2025, "11012", 2),
                                     ("26.6월", "202606", 2026, "11012", 2)]:
            o = pl(dc, y, rc, "OFS", "ifrs-full_ProfitLoss")
            # 연결 순이익은 지배기업 소유주지분 기준. 해당 계정이 없는 회사(신한·우리금융·메리츠)는 연결 전체 순이익으로 대체
            c = pl(dc, y, rc, "CFS", "ifrs-full_ProfitLossAttributableToOwnersOfParent")
            c_note = "연결=지배기업 순이익"
            if c is None:
                c = pl(dc, y, rc, "CFS", "ifrs-full_ProfitLoss")
                c_note = "연결=전체 순이익(지배기업 계정 없음)"
            add(nm, "당기순이익", lab, g("E", bm), None if o is None else o * mult, None if c is None else c * mult,
                c_note + (", DART는 반기누적×2(연환산 가정)" if mult == 2 else ""))
        for item, acct, aid in [("자본 평잔", "I", "ifrs-full_Equity"), ("총자산 평잔", "A", "ifrs-full_Assets")]:
            for lab, bm, y in [("FY24", "202412", 2024), ("FY25", "202512", 2025)]:
                def avg(fs):
                    a1, a0 = bs(dc, y, fs, aid), bs(dc, y - 1, fs, aid)
                    return (a1 + a0) / 2 if a1 is not None and a0 is not None else None
                add(nm, item, lab, g(acct, bm), avg("OFS"), avg("CFS"), "DART = (전년말+당년말)/2")
        # 하나캐피탈 25.6월 총자산 평잔 이상치 확인용
        if nm == "하나캐피탈":
            add(nm, "총자산 평잔", "25.6월", g("A", "202506"),
                amt(dart_rows(dc, 2025, "11012", "OFS"), "ifrs-full_Assets", ("BS",), "11012", False),
                amt(dart_rows(dc, 2025, "11012", "CFS"), "ifrs-full_Assets", ("BS",), "11012", False),
                "DART = 2025.6월말 자산총계. FISIS 값이 전후 분기와 어긋나는 이상치")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["회사명", "항목", "시점", "FISIS(십억원)", "DART별도", "DART연결", "FISIS/별도", "FISIS/연결",
                    "판정(별도)", "판정(연결)", "비고"])
        w.writerows(rows)
    from collections import Counter
    cnt = Counter((r[1], r[8]) for r in rows)
    print(f"저장: {OUT.relative_to(REPO_ROOT)} ({len(rows)}행)")
    for k in sorted(cnt):
        print("  ", k, cnt[k])


if __name__ == "__main__":
    main()
