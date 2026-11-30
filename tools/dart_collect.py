"""DART(OpenDART) 수집 — 캐피탈 비교 6개사 정기공시 목록 + 재무제표

인증키는 환경변수 DART_API_KEY 로만 받는다(하드코딩·출력 금지).

사용:
    python3 tools/dart_collect.py list                 # 정기공시(사업·반기·분기보고서 등) 목록
    python3 tools/dart_collect.py fin                  # 단일회사 전체 재무제표 — 연결(CFS)·별도(OFS) 둘 다
    python3 tools/dart_collect.py fin --years 2025 2026 --fs OFS

저장 위치: capital/dart/raw/  (append-only: 이미 있는 파일은 건너뛴다)
    list/{corp_code}.json
    fin/{corp_code}_{year}_{reprt}_{fs}.json   (fs: CFS 연결 / OFS 별도 — 둘 다 보관)
    fin_missing.json                           (조회했지만 데이터 없는 조합 기록)

중단 규칙: status 020(요청 제한 초과)·010/011/012(키·IP 문제)는 즉시 중단하고 부분 결과를 남긴다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://opendart.fss.or.kr/api"
REPO_ROOT = Path(__file__).resolve().parent.parent
RAW = REPO_ROOT / "capital" / "dart" / "raw"
INTERVAL = 0.3

COMPANIES = {
    "00161408": "KB캐피탈",
    "00137456": "신한캐피탈",
    "00208514": "현대캐피탈",
    "00152932": "하나캐피탈",
    "00209443": "우리금융캐피탈",
    "00933504": "메리츠캐피탈",
}
# 보고서 코드: 1분기 11013 / 반기 11012 / 3분기 11014 / 사업 11011
REPRTS = {"11013": "1Q", "11012": "H1", "11014": "3Q", "11011": "FY"}
FATAL = {"010", "011", "012", "020"}


class Fatal(RuntimeError):
    pass


def key() -> str:
    k = (os.environ.get("DART_API_KEY") or "").strip()
    if not k:
        sys.exit("환경변수 DART_API_KEY 미설정")
    return k


def call(endpoint: str, params: dict) -> dict:
    q = urllib.parse.urlencode({"crtfc_key": key(), **params})
    with urllib.request.urlopen(f"{BASE}/{endpoint}.json?{q}", timeout=30) as r:
        d = json.loads(r.read().decode("utf-8"))
    st = d.get("status")
    if st in FATAL:
        raise Fatal(f"DART status {st}: {d.get('message')} ({endpoint})")
    time.sleep(INTERVAL)
    return d


def collect_list(bgn: str, end: str):
    out_dir = RAW / "list"
    out_dir.mkdir(parents=True, exist_ok=True)
    for cd, nm in COMPANIES.items():
        rows, page, total_page = [], 1, 1
        while page <= total_page:
            d = call("list", {"corp_code": cd, "bgn_de": bgn, "end_de": end,
                              "pblntf_ty": "A", "page_count": "100", "page_no": str(page)})
            if d["status"] == "013":  # 조회 데이터 없음
                break
            if d["status"] != "000":
                print(f"[{nm}] status={d['status']} {d.get('message')}")
                break
            rows += d.get("list", [])
            total_page = int(d.get("total_page", 1))
            page += 1
        path = out_dir / f"{cd}.json"
        # 목록은 매번 최신으로 덮어쓴다(공시가 계속 추가되는 메타 목록이며 raw 재무와 성격이 다름)
        path.write_text(json.dumps({"corp_code": cd, "corp_name": nm, "bgn_de": bgn, "end_de": end,
                                    "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{nm}] 정기공시 {len(rows)}건 → {path.relative_to(REPO_ROOT)}")


def collect_fin(years: list[int], fs_list: list[str]):
    """연결(CFS)·별도(OFS)를 각각 따로 받는다. 이미 있는 파일은 건너뛴다.

    과거 버전은 연결이 있으면 별도를 받지 않았다(별도가 필요한 FISIS 대조에 쓸 수 없었음).
    fin_missing.json 의 옛 항목('no data(CFS/OFS)')은 두 기준 모두 없는 것으로 본다.
    """
    out_dir = RAW / "fin"
    out_dir.mkdir(parents=True, exist_ok=True)
    miss_path = RAW / "fin_missing.json"
    missing = json.loads(miss_path.read_text(encoding="utf-8")) if miss_path.exists() else []
    seen_missing = {(m[0], m[1], m[2], "*" if str(m[3]).startswith("no data") else m[3]) for m in missing}
    calls = saved = 0
    try:
        for cd, nm in COMPANIES.items():
            for y in years:
                for rc, rl in REPRTS.items():
                    for fs in fs_list:
                        if (out_dir / f"{cd}_{y}_{rc}_{fs}.json").exists():
                            continue
                        if (cd, str(y), rc, "*") in seen_missing or (cd, str(y), rc, fs) in seen_missing:
                            continue
                        d = call("fnlttSinglAcntAll", {"corp_code": cd, "bsns_year": str(y),
                                                       "reprt_code": rc, "fs_div": fs})
                        calls += 1
                        if d["status"] == "000" and d.get("list"):
                            (out_dir / f"{cd}_{y}_{rc}_{fs}.json").write_text(
                                json.dumps({"corp_code": cd, "corp_name": nm, "bsns_year": y,
                                            "reprt_code": rc, "fs_div": fs, "rows": d["list"]},
                                           ensure_ascii=False, indent=1), encoding="utf-8")
                            saved += 1
                        else:
                            missing.append([cd, str(y), rc, fs])
                            print(f"  없음: {nm} {y} {rl} {fs} (status {d['status']})")
    finally:
        miss_path.write_text(json.dumps(missing, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"호출 {calls}회, 저장 {saved}건, 데이터 없음 누적 {len(missing)}건")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("list")
    pl.add_argument("--bgn", default="20230101")
    pl.add_argument("--end", default=dt.date.today().strftime("%Y%m%d"))
    pf = sub.add_parser("fin")
    pf.add_argument("--years", nargs="+", type=int, default=[2023, 2024, 2025, 2026])
    pf.add_argument("--fs", nargs="+", default=["CFS", "OFS"], choices=["CFS", "OFS"],
                    help="CFS=연결, OFS=별도. FISIS는 별도 기준이므로 대조에는 OFS를 쓴다")
    a = p.parse_args()
    try:
        collect_list(a.bgn, a.end) if a.cmd == "list" else collect_fin(a.years, a.fs)
    except Fatal as e:
        sys.exit(f"치명적 오류로 중단: {e}")
