#!/usr/bin/env python3
"""DRAMeXchange 메인 페이지의 현물가 표를 읽어 data/prices.csv에 누적하고 data.js를 다시 만든다.

사용법
  python scripts/update.py                 # 사이트에서 받아와 갱신
  python scripts/update.py --html page.html  # 저장해 둔 HTML로 테스트
  python scripts/update.py --build-only     # 수집 없이 data.js만 다시 생성
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "prices.csv"
JS_PATH = ROOT / "data.js"
URL = "https://www.dramexchange.com/"

FIELDS = ["date", "time", "category", "item", "high", "low",
          "session_high", "session_low", "avg", "change_pct", "source"]

# 사이트 표 제목 → (대시보드 구분, 거래 단위, 공시 주기)
SECTIONS = {
    "DRAM Spot Price":   ("DRAM 칩",     "칩 1개",   "일간"),
    "Module Spot Price": ("DRAM 모듈",   "모듈 1개", "주간"),
    "Flash Spot Price":  ("NAND 플래시", "칩 1개",   "주간"),
    "Wafer Spot Price":  ("NAND 웨이퍼", "다이 1개", "주간"),
}
CATEGORY_ORDER = [v[0] for v in SECTIONS.values()]
# 사이트 표 순서. 여기에 없는 새 품목은 뒤에 붙는다.
ITEM_ORDER = [
    "DDR5 16Gb (2Gx8) 4800/5600", "DDR5 16Gb (2Gx8) eTT", "DDR4 16Gb (2Gx8) 3200", "DDR4 16Gb (2Gx8) eTT",
    "DDR4 8Gb (1Gx8) 3200", "DDR4 8Gb (1Gx8) eTT", "DDR3 4Gb 512Mx8 1600/1866",
    "DDR5 UDIMM 16GB 4800/5600", "DDR5 RDIMM 32GB 4800/5600", "DDR4 UDIMM 16GB 3200",
    "SLC 2Gb 256MBx8", "SLC 1Gb 128MBx8", "MLC 64Gb 8GBx8", "MLC 32Gb 4GBx8",
    "512Gb TLC", "256Gb TLC", "128Gb TLC",
]
META = {v[0]: {"unit": v[1], "freq": v[2]} for v in SECTIONS.values()}

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
STAMP_RE = re.compile(r"Last Update:\s*([A-Za-z]{3})[a-z]*\.?\s*(\d{1,2}),?\s+(\d{4})\s+(\d{1,2}:\d{2})")
KST = timezone(timedelta(hours=9))


def fetch_html() -> str:
    import requests

    headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
        "Accept-Language": "en-US,en;q=0.9",
    }
    last = None
    for attempt in range(3):
        try:
            r = requests.get(URL, headers=headers, timeout=30)
            r.raise_for_status()
            return r.text
        except Exception as e:  # 네트워크 일시 오류는 재시도
            last = e
            time.sleep(10 * (attempt + 1))
    raise SystemExit(f"페이지를 받지 못했습니다: {last}")


def num(text: str):
    t = text.replace(",", "").replace("%", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


def parse(html: str) -> list[dict]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    rows: list[dict] = []
    for box in soup.select("div.left_tab"):
        title = box.select_one("td.title_left")
        stamp = box.select_one("span.tab_time")
        if not title or not stamp:
            continue
        name = title.get_text(" ", strip=True)
        if name not in SECTIONS:
            continue
        category = SECTIONS[name][0]
        m = STAMP_RE.search(stamp.get_text(" ", strip=True))
        if not m:
            print(f"[경고] {name}: 공시 시각을 읽지 못했습니다", file=sys.stderr)
            continue
        mon, day, year, hm = m.groups()
        date = f"{int(year):04d}-{MONTHS[mon.lower()]:02d}-{int(day):02d}"
        hm = f"{int(hm.split(':')[0]):02d}:{hm.split(':')[1]}"

        for tr in box.select("tr"):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 7 or "tab_tr_gray2" not in (tds[0].get("class") or []):
                continue
            vals = [num(td.get_text(" ", strip=True)) for td in tds[1:7]]
            if vals[4] is None or vals[4] <= 0:
                continue
            rows.append({
                "date": date, "time": hm, "category": category,
                "item": tds[0].get_text(" ", strip=True),
                "high": vals[0], "low": vals[1],
                "session_high": vals[2], "session_low": vals[3],
                "avg": vals[4], "change_pct": vals[5],
                "source": "www.dramexchange.com",
            })
    return rows


def load_csv() -> list[dict]:
    if not CSV_PATH.exists():
        return []
    with CSV_PATH.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save_csv(rows: list[dict]) -> None:
    rows.sort(key=lambda r: (r["date"], r["category"], r["item"]))
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in FIELDS})


def upsert(existing: list[dict], new: list[dict]) -> tuple[list[dict], int]:
    """(공시일, 구분, 품목)마다 한 행. 같은 날 여러 세션이면 더 늦은 세션으로 덮어쓴다."""
    idx = {(r["date"], r["category"], r["item"]): i for i, r in enumerate(existing)}
    changed = 0
    for r in new:
        key = (r["date"], r["category"], r["item"])
        if key in idx:
            old = existing[idx[key]]
            same = old["time"] == r["time"] and num(str(old["avg"])) == r["avg"]
            if r["time"] >= old["time"] and not same:
                existing[idx[key]] = r
                changed += 1
        else:
            idx[key] = len(existing)
            existing.append(r)
            changed += 1
    return existing, changed


def build_js(rows: list[dict]) -> None:
    cats: dict[str, dict] = {}
    stamps: dict[str, str] = {}
    for r in sorted(rows, key=lambda r: (r["date"], r["time"])):
        c = cats.setdefault(r["category"], {})
        it = c.setdefault(r["item"], {"series": [], "latest": None})
        it["series"].append([r["date"], num(str(r["avg"]))])
        it["latest"] = {k: (num(str(r[k])) if k not in ("date", "time", "source") and r.get(k) not in ("", None) else r.get(k) or None)
                        for k in ("date", "time", "high", "low", "session_high", "session_low", "avg", "change_pct", "source")}
        stamps[r["category"]] = f'{r["date"]} {r["time"]}'

    order = CATEGORY_ORDER + [c for c in cats if c not in CATEGORY_ORDER]
    data = {
        "generated": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "source": URL,
        "categories": [
            {"name": c, **META.get(c, {"unit": "", "freq": ""}), "lastUpdate": stamps.get(c),
             "items": [{"name": n, **cats[c][n]} for n in sorted(
                 cats[c], key=lambda n: (ITEM_ORDER.index(n) if n in ITEM_ORDER else 999, n))]}
            for c in order if c in cats
        ],
    }
    JS_PATH.write_text("window.DRAM_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
                       encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", help="사이트 대신 읽을 HTML 파일")
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args()

    rows = load_csv()
    if not a.build_only:
        html = Path(a.html).read_text(encoding="utf-8") if a.html else fetch_html()
        new = parse(html)
        got = {r["category"] for r in new}
        print(f"수집 {len(new)}행: " + ", ".join(f"{c} {sum(r['category'] == c for r in new)}" for c in CATEGORY_ORDER))
        if "DRAM 칩" not in got:
            # 사이트 구조가 바뀌었거나 차단된 경우: 실패로 끝내 Actions 알림을 받는다
            raise SystemExit("DRAM 현물가 표를 찾지 못했습니다. 사이트 구조 변경 또는 접속 차단을 확인하세요.")
        rows, changed = upsert(rows, new)
        print(f"신규·변경 {changed}행")
        if changed == 0 and JS_PATH.exists():
            print("새 공시가 없어 파일을 그대로 둡니다.")
            return
        save_csv(rows)
    build_js(rows)
    print(f"data.js 생성 완료 ({JS_PATH.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
