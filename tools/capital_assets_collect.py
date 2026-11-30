"""캐피탈 부문별 자산현황 수집 — 리스자산(109)·할부금융자산(108)

FISIS 여전 통계표 S{권역}109(리스자산, 렌탈자산 포함) / S{권역}108(할부금융자산)을
회사별로 조회해 JSON으로 저장한다. 기존 tools/fisis_collect.py 의 call()/rows() 를 재사용한다.
키는 환경변수 FISIS_AUTH_KEY(앞뒤 공백 제거).

사용:
    python3 tools/capital_assets_collect.py --out <저장 폴더>
    # 먼저 임시 폴더에 받아 검증한 뒤 capital/raw/ 아래 새 폴더로 옮긴다(기존 raw 수정 금지)

대상: 109 = 비교 6개사 + JB우리·롯데·NH농협·BNK·iM·IBK / 108 = 비교 6개사
권역별 list_no: K→SK, T→ST, N→SN (카탈로그에 해당 표가 없으면 건너뛰고 보고)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["FISIS_AUTH_KEY"] = (os.environ.get("FISIS_AUTH_KEY") or "").strip()
import fisis_collect as fc  # noqa: E402

fc.REQUEST_INTERVAL_SEC = 1.0

# (이름, financeCd, 권역)
BASE6 = [("KB캐피탈", "0010250", "K"), ("신한캐피탈", "0010238", "K"), ("현대캐피탈", "0010271", "T"),
         ("하나캐피탈", "0010268", "T"), ("우리금융캐피탈", "0010255", "T"), ("메리츠캐피탈", "0013202", "T")]
EXTRA6 = [("JB우리캐피탈", "0010267", "T"), ("롯데캐피탈", "0010259", "T"), ("NH농협캐피탈", "0011797", "T"),
          ("BNK캐피탈", "0012452", "K"), ("iM캐피탈", "0012303", "K"), ("IBK캐피탈", "0010741", "N")]
TABLES = {"109": BASE6 + EXTRA6, "108": BASE6}


def catalog_lists() -> dict[str, set[str]]:
    cat = json.loads((fc.REPO_ROOT / "capital" / "schema" / "fisis_catalog.json").read_text(encoding="utf-8"))
    return {d: {s["list_no"] for s in v["statistics"]} for d, v in cat["divisions"].items()}


def call_retry(endpoint, params, tries=4):
    for n in range(1, tries + 1):
        try:
            return fc.call(endpoint, params)
        except fc.FisisFatalError:
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if n == tries:
                raise fc.FisisFatalError(f"네트워크 오류 반복: {e}") from e
            time.sleep(30 * n)


def main(out: Path, start: str, end: str):
    out.mkdir(parents=True, exist_ok=True)
    lists = catalog_lists()
    log, skipped = [], []
    calls = 0
    try:
        for tbl, cos in TABLES.items():
            for nm, cd, div in cos:
                list_no = f"S{div}{tbl}"
                if list_no not in lists.get(div, set()):
                    skipped.append((nm, cd, list_no, "카탈로그에 해당 통계표 없음"))
                    continue
                params = {"financeCd": cd, "listNo": list_no, "term": "Q", "startBaseMm": start, "endBaseMm": end}
                calls += 1
                try:
                    root = call_retry("statisticsInfoSearch", params)
                except fc.FisisApiError as e:
                    log.append((tbl, nm, cd, list_no, "ERR", str(e)))
                    continue
                rows = fc.rows(root)
                cols = {c.findtext("column_id"): c.findtext("column_nm") for c in root.iterfind("./description/column")}
                unit = root.findtext("./description/unit")
                (out / f"{list_no}_{cd}.json").write_text(json.dumps(
                    {"query": params | {"sector": "capital"}, "columns": cols, "unit": unit, "rows": rows},
                    ensure_ascii=False, indent=2), encoding="utf-8")
                log.append((tbl, nm, cd, list_no, "000", f"{len(rows)}행, unit={unit}"))
    except fc.FisisFatalError as e:
        print(f"!! 치명적 오류로 중단: {e}")
        sys.exit(2)
    finally:
        (out / "_collect_log.json").write_text(json.dumps({"calls": calls, "log": log, "skipped": skipped},
                                                           ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"호출 {calls}회")
    for r in log:
        print("  ", *r)
    for s in skipped:
        print("  건너뜀", *s)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--start", default="202303")
    p.add_argument("--end", default="202606")
    a = p.parse_args()
    main(a.out, a.start, a.end)
