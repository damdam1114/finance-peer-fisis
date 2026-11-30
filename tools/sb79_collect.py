"""저축은행 현존 79사 업권 M/S 원천 수집 — FISIS Open API (claude.ai FISIS 프로젝트 통합)

`savings-bank/processed/업권MS/sb_79_2312_2606.csv` (long format, 백만원)를 재현·갱신한다.
기존 tools/fisis_collect.py 의 call()/rows() 를 재사용한다. 인증키는 환경변수 FISIS_AUTH_KEY (앞뒤 공백 제거).

사용:
    # 1) 회사 목록 + 지표 raw 수집 (이어받기 가능: 이미 있는 raw 파일은 건너뜀)
    python3 tools/sb79_collect.py fetch --start 202312 --end 202606
    # 2) raw → CSV (long, 백만원). 기본 출력은 savings-bank/processed/업권MS/ 아래 새 파일
    python3 tools/sb79_collect.py build --start 202312 --end 202606 \
        --points 202312 202412 202503 202506 202512 202603 202606 --out /tmp/sb_79_check.csv
    # 3) 기존 CSV와 대조
    python3 tools/sb79_collect.py compare /tmp/sb_79_check.csv savings-bank/processed/업권MS/sb_79_2312_2606.csv

다음 갱신(202609 공시 후): fetch --start 202412 --end 202609 → build --points ... 202609 --out .../sb_79_2312_2609.csv.
이전 파일은 그대로 두고 새 파일로 저장한다(덮어쓰지 않음).

호출 규칙(실측)
- financeCd 는 호출당 1개사, 기간은 한 호출에 묶는다(최대 40분기).
- SE003·SE004 는 accountCd 필수(생략 시 응답 잘림). SE019·SE033·SE035 는 생략 후 필터.
- 원 단위 응답 → ÷1,000,000 (백만원, 사사오입).
- 020(일일 한도)·021(IP)·429 는 즉시 중단하고 부분 결과를 남긴다.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["FISIS_AUTH_KEY"] = (os.environ.get("FISIS_AUTH_KEY") or "").strip()
import fisis_collect as fc  # noqa: E402

REPO_ROOT = fc.REPO_ROOT
RAW_ROOT = REPO_ROOT / "savings-bank" / "raw"

# (열 이름, listNo, accountCd, accountCd를 호출에 넣는지)
METRICS = [
    ("총자산", "SE003", "A", True),
    ("대출금", "SE003", "A33", True),
    ("예수금", "SE004", "A111", True),
    ("BIS자기자본", "SE035", "A", False),
    ("위험가중자산", "SE035", "B", False),
    ("고정이하여신", "SE019", "B1", False),
    ("연체금액", "SE019", "C1", False),
    ("이자손익", "SE033", "A1", False),
    ("대손충당금전입", "SE033", "A5", False),
    ("당기순이익", "SE033", "A", False),
]
# 호출 단위: (listNo, accountCd 또는 None)
CALLS = [("SE003", "A"), ("SE003", "A33"), ("SE004", "A111"),
         ("SE035", None), ("SE019", None), ("SE033", None)]
UNIT = 1_000_000  # 원 → 백만원


fc.REQUEST_INTERVAL_SEC = 1.0  # 실측: 0.4초 간격으로 60여 건 연속 호출 시 연결 거부가 발생해 늘림


def call_retry(endpoint: str, params: dict, tries: int = 4):
    """네트워크 오류(연결 거부·타임아웃)는 대기 후 재시도. 020/021/429 는 재시도하지 않고 그대로 올린다."""
    import time
    import urllib.error
    for n in range(1, tries + 1):
        try:
            return fc.call(endpoint, params)
        except fc.FisisFatalError:
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if n == tries:
                raise fc.FisisFatalError(f"네트워크 오류가 반복되어 중단: {e}") from e
            wait = 30 * n
            print(f"  네트워크 오류({e}) — {wait}초 후 재시도 {n}/{tries - 1}")
            time.sleep(wait)


def raw_dir(start: str, end: str) -> Path:
    return RAW_ROOT / f"79사_{start}_{end}"


def live_companies() -> list[dict]:
    cos = fc.rows(call_retry("companySearch", {"partDiv": "E"}))
    return [c for c in cos if "[폐]" not in c["finance_nm"]]


def fetch(start: str, end: str):
    d = raw_dir(start, end)
    d.mkdir(parents=True, exist_ok=True)
    cos = live_companies()
    (d / "_companies.json").write_text(json.dumps(cos, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"현존사 {len(cos)}곳 (companySearch E, [폐] 제외)")
    calls = skipped = failed = 0
    try:
        for i, c in enumerate(cos, 1):
            cd = c["finance_cd"]
            for list_no, acct in CALLS:
                path = d / f"{list_no}_{acct or 'ALL'}_{cd}.json"
                if path.exists():
                    skipped += 1
                    continue
                params = {"financeCd": cd, "listNo": list_no, "term": "Q",
                          "startBaseMm": start, "endBaseMm": end}
                if acct:
                    params["accountCd"] = acct
                try:
                    root = call_retry("statisticsInfoSearch", params)
                except fc.FisisApiError as e:
                    failed += 1
                    print(f"  실패 {cd} {list_no}/{acct}: {e}")
                    continue
                calls += 1
                unit = root.findtext("./description/unit")
                path.write_text(json.dumps({"query": params, "unit": unit, "rows": fc.rows(root)},
                                           ensure_ascii=False), encoding="utf-8")
            if i % 10 == 0:
                print(f"  진행 {i}/{len(cos)}  (호출 {calls}, 건너뜀 {skipped}, 실패 {failed})")
    except fc.FisisFatalError as e:
        print(f"!! 치명적 오류로 중단: {e}\n!! 이어받기: 같은 명령을 다시 실행하면 저장된 raw는 건너뛴다.")
        sys.exit(2)
    print(f"완료: 호출 {calls}, 건너뜀 {skipped}, 실패 {failed}")


def load_values(d: Path, cd: str, list_no: str, acct_key: str, acct: str) -> dict[str, str]:
    p = d / f"{list_no}_{acct_key}_{cd}.json"
    if not p.exists():
        return {}
    out = {}
    for r in json.loads(p.read_text(encoding="utf-8"))["rows"]:
        if r["account_cd"] == acct and r.get("a") not in (None, ""):
            out[r["base_month"]] = r["a"]
    return out


def to_million(v: str) -> int:
    """원 → 백만원, 사사오입(0.5는 0에서 먼 쪽).
    원본 sb_79_2312_2606.csv 는 반올림 방식이 일정하지 않아(105,017.5→105017, 548,543.64→548543,
    94,943.6→94944 등 ±1 혼재) 규칙으로 재현할 수 없다. 오차가 가장 작은 사사오입을 쓴다."""
    from decimal import ROUND_HALF_UP, Decimal
    return int((Decimal(v) / UNIT).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def build(start: str, end: str, points: list[str], out: Path):
    d = raw_dir(start, end)
    cos = json.loads((d / "_companies.json").read_text(encoding="utf-8"))
    header = ["기준월", "financeCd", "회사", *[m[0] for m in METRICS]]
    rows, missing = [], []
    for c in cos:
        cd = c["finance_cd"]
        series = {}
        for name, list_no, acct, with_acct in METRICS:
            series[name] = load_values(d, cd, list_no, acct if with_acct else "ALL", acct)
        for pt in points:
            vals = []
            for name, *_ in METRICS:
                v = series[name].get(pt)
                if v is None:
                    missing.append((cd, c["finance_nm"], pt, name))
                vals.append("" if v is None else to_million(v))
            rows.append([pt, cd, c["finance_nm"], *vals])
    rows.sort(key=lambda r: (r[0], r[1]))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"저장: {out} ({len(rows)}행, 누락 셀 {len(missing)})")
    for m in missing[:20]:
        print("  누락", m)


def compare(a: Path, b: Path):
    def load(p):
        return {(r["기준월"], r["financeCd"]): r for r in csv.DictReader(p.open(encoding="utf-8-sig"))}
    A, B = load(a), load(b)
    only_a, only_b = set(A) - set(B), set(B) - set(A)
    diff = []
    for k in sorted(set(A) & set(B)):
        for col in A[k]:
            if col in ("회사",):
                continue
            if A[k][col] != B[k][col]:
                diff.append((k, col, A[k][col], B[k][col]))
    cells = sum(len(v) - 3 for v in A.values())  # 기준월·financeCd·회사 제외
    small = [x for x in diff if abs(int(x[2]) - int(x[3])) <= 1]
    big = [x for x in diff if abs(int(x[2]) - int(x[3])) > 1]
    print(f"행 {len(A)} vs {len(B)} / 한쪽에만 있는 행 {len(only_a)}·{len(only_b)} / 비교 셀 {cells}")
    print(f"값이 다른 셀 {len(diff)} = ±1(반올림 차이) {len(small)} + 2 이상(실제 값 차이) {len(big)}")
    for x in sorted(big, key=lambda x: -abs(int(x[2]) - int(x[3]))):
        print("  실제 차이", x[0], x[1], "재현", x[2], "원본", x[3], "Δ", int(x[2]) - int(x[3]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    pf = sub.add_parser("fetch")
    pf.add_argument("--start", default="202312")
    pf.add_argument("--end", default="202606")
    pb = sub.add_parser("build")
    pb.add_argument("--start", default="202312")
    pb.add_argument("--end", default="202606")
    pb.add_argument("--points", nargs="+",
                    default=["202312", "202412", "202503", "202506", "202512", "202603", "202606"])
    pb.add_argument("--out", required=True, type=Path)
    pc = sub.add_parser("compare")
    pc.add_argument("a", type=Path)
    pc.add_argument("b", type=Path)
    a = p.parse_args()
    if a.cmd == "fetch":
        fetch(a.start, a.end)
    elif a.cmd == "build":
        build(a.start, a.end, a.points, a.out)
    else:
        compare(a.a, a.b)
