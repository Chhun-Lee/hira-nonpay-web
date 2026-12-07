"""results/<phase>/results.json과 load_cost.csv를 읽어 변경 전후 비교표(results/summary.md)를 만든다.

사용: python -I summarize.py [--phases before after]
"""
import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # 결과 디렉터리 옆에 __pycache__를 남기지 않는다
sys.path.insert(0, str(HERE))
from measure import condition_order  # noqa: E402
RESULTS = HERE.parent / "results"
LOCATION_LABEL = {"gangnam": "강남역", "hongcheon": "홍천읍"}
VARIANT_LABEL = {
    "base": "병원 기본",
    "clcd": "병원 종별(31)",
    "opennow": "병원 openNow(병원급)",
    "price-PDZ010000": "가격 PDZ010000",
    "price-HE1110000": "가격 HE1110000",
    "base-nobox": "진단: 박스 없음",
    "base-nodist": "진단: 거리 조건 없음",
    "base-innerdist": "진단: 거리 조건을 박스 뒤로",
    "base-force": "진단: 인덱스 강제",
    "base-innerdist-force": "진단: 박스 뒤 거리 + 인덱스 강제",
}
SHORT_KEY = {
    "uk_hospital_ykiho_snapshot": "uk",
    "uk_nonpay_price_snapshot_code_ykiho": "uk_price",
    "idx_hospital_snapshot_lat_lng": "idx_lat_lng",
    "idx_nonpay_price_snapshot_ykiho": "idx_price_ykiho",
    "PRIMARY": "PK",
}


def load(phase):
    path = RESULTS / phase / "results.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def median(values):
    return statistics.median(values)


def access_text(explain):
    parts = []
    for a in explain["access"]:
        key = SHORT_KEY.get(a["key"], a["key"])
        method = a["method"].replace("Single-row index lookup", "eq_ref").replace("Index lookup", "ref") \
            .replace("Index range scan", "range").replace("Table scan", "scan").replace("Covering index", "covering")
        parts.append(f"{a['table']} {method}{'(' + key + ')' if key else ''}")
    return " → ".join(parts)


def rows_text(explain):
    return " / ".join(f"{a['table']} {a['rows']:,.0f}" for a in explain["access"])


def describe(q):
    first = q["explain"][0]
    # 반복마다 접근 방식이 같은지 확인한다
    assert all(access_text(e) == access_text(first) for e in q["explain"]), q["query"]
    times = [e["root_ms"] for e in q["explain"]]
    order = " | ".join(condition_order(f["condition"]) for f in first["filters"])
    icp = q["counters"]["icp"]
    handler = q["counters"]["handler"]
    return {
        "access": access_text(first),
        "rows": rows_text(first),
        "explain_median": median(times),
        "explain_range": (min(times), max(times)),
        "plain_median": median(q["plain_ms"]),
        "order": order or "-",
        "icp_attempts": icp.get("icp_attempts", 0),
        "icp_match": icp.get("icp_match", 0),
        "handler_next": handler.get("Handler_read_next", 0),
        "handler_rnd_next": handler.get("Handler_read_rnd_next", 0),
    }


def split_name(name):
    loc, radius, variant = name.split("-", 2)
    return LOCATION_LABEL.get(loc, loc), radius, VARIANT_LABEL.get(variant, variant)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phases", nargs="+", default=["before", "after", "after-diagnostic"])
    args = parser.parse_args()
    data = {p: load(p) for p in args.phases}
    data = {p: d for p, d in data.items() if d}
    lines = ["# EXP-003 측정 요약", "",
             "`scripts/summarize.py`가 `results/<phase>/results.json`에서 생성한다. 시간 단위는 ms, 5회 중앙값이다.",
             "읽은 행 수는 EXPLAIN ANALYZE 접근 노드의 rows×loops(ICP 통과 후 서버로 올라온 행)다.",
             "ICP 시도는 InnoDB `icp_attempts` 변화량으로, 인덱스 범위에서 조건을 평가한 항목 수다.", ""]
    for phase, d in data.items():
        lines.append(f"- {phase}: 측정 중 버퍼 풀 디스크 읽기 {d['buffer_pool_reads_during_measurement']}회")
    lines.append("")

    for group, title in (("location", "위치 쿼리"), ("diagnostic", "진단 변형(애플리케이션 SQL 아님)"),
                         ("diagnostic-after", "인덱스 추가 후 진단 변형(애플리케이션 SQL 아님)"),
                         ("side-effects", "snapshot_id 선두 쿼리(부수 효과)")):
        lines += [f"## {title}", ""]
        header = "| 쿼리 | 단계 | 접근 방식 | 읽은 행 | ICP 시도/통과 | EXPLAIN ANALYZE 중앙값(최소~최대) | 일반 실행 중앙값 | Filter 순서 |"
        lines += [header, "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |"]
        def order(n):
            parts = n.split("-")
            radius = int(parts[1].removesuffix("km")) if len(parts) > 1 and parts[1].endswith("km") else 0
            return parts[0], radius, n

        names = sorted({q["query"] for d in data.values() for q in d["queries"] if q["group"] == group}, key=order)
        for name in names:
            for phase, d in data.items():
                q = next((q for q in d["queries"] if q["query"] == name), None)
                if q is None:
                    continue
                s = describe(q)
                lo, hi = s["explain_range"]
                label = " ".join(split_name(name)) if group != "side-effects" else name
                lines.append(
                    f"| {label} | {phase} | {s['access']} | {s['rows']} | "
                    f"{s['icp_attempts']:,}/{s['icp_match']:,} | {s['explain_median']:.2f} ({lo:.2f}~{hi:.2f}) | "
                    f"{s['plain_median']:.2f} | {s['order']} |")
        lines.append("")

    load_rows = []
    for phase in data:
        path = RESULTS / phase / "load_cost.csv"
        if path.exists():
            with open(path, encoding="utf-8") as f:
                load_rows += list(csv.DictReader(f))
    if load_rows:
        lines += ["## 적재·정리 비용", "",
                  "| 단계 | 행 | 문장 | 적재 문장 실행 합 중앙값(최소~최대) | 정리 DELETE 중앙값(최소~최대) |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for phase in data:
            rows = [r for r in load_rows if r["phase"] == phase]
            if not rows:
                continue
            load_ms = [float(r["load_sum_ms"]) for r in rows]
            delete_ms = [float(r["delete_ms"]) for r in rows]
            lines.append(f"| {phase} | {int(rows[0]['rows']):,} | {rows[0]['statements']} | "
                         f"{median(load_ms):.1f} ({min(load_ms):.1f}~{max(load_ms):.1f}) | "
                         f"{median(delete_ms):.1f} ({min(delete_ms):.1f}~{max(delete_ms):.1f}) |")
        lines.append("")

    (RESULTS / "summary.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
