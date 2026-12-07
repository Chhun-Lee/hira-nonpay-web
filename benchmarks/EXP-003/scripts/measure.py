"""EXP-003 실행 계획 측정.

컨테이너 안의 mysql 클라이언트를 docker exec로 부른다. 비밀번호는 환경 변수 MYSQL_PWD로만 넘긴다.

쿼리 파일 하나마다
  1. Warm-up: 본 쿼리 1회, EXPLAIN ANALYZE 1회(기록하지 않음)
  2. EXPLAIN ANALYZE 5회: 루트 actual time, 테이블 접근 방식과 실제 행 수, Filter 조건
  3. 일반 실행 5회: performance_schema.events_statements_history의 TIMER_WAIT(결과 전송 포함)
  4. 카운터 1회: 세션 Handler_read_*와 InnoDB ICP 지표(icp_attempts 등)의 변화량

사용 예:
  MYSQL_PWD=... python -I measure.py --phase before --sql ../sql/location ../sql/diagnostic ../sql/side-effects
"""
import argparse
import csv
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPS = 5
PLAIN_TAG = "/* exp003-plain */"

NODE = re.compile(
    r"^(?P<indent>\s*)-> (?P<desc>.*?)\s*(?:\(cost=[^)]*\)\s*)?"
    r"\(actual time=(?P<t1>[\d.e+-]+)\.\.(?P<t2>[\d.e+-]+) rows=(?P<rows>[\d.e+-]+) loops=(?P<loops>\d+)\)\s*$")
ACCESS = re.compile(r"^(?P<method>.*?(?:scan|lookup)) on (?P<table>\w+)(?: using (?P<key>\w+))?")


def mysql(container, db, sql):
    cmd = ["docker", "exec", "-i", "-e", "MYSQL_PWD", container,
           "mysql", "-uroot", "--comments", "-N", "-B", "-r", "--default-character-set=utf8mb4", db]
    proc = subprocess.run(cmd, input=sql.encode("utf-8"), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace"))
    return proc.stdout.decode("utf-8", "replace")


def parse_plan(text):
    """EXPLAIN ANALYZE 트리에서 루트 시간, 접근 노드, Filter를 뽑는다."""
    nodes = []
    for line in text.splitlines():
        m = NODE.match(line)
        if m:
            nodes.append(m)
    if not nodes:
        raise ValueError("EXPLAIN ANALYZE 결과를 읽지 못했다:\n" + text)
    access, filters = [], []
    for m in nodes:
        desc = m["desc"]
        rows_total = float(m["rows"]) * int(m["loops"])
        if desc.startswith("Filter: "):
            filters.append({"condition": desc.removeprefix("Filter: "), "rows": rows_total})
            continue
        a = ACCESS.match(desc)
        if a and not desc.startswith(("Sort", "Limit", "Aggregate", "Group", "Stream", "Nested", "Inner", "Hash")):
            icp = re.search(r"with index condition: (.*)$", desc)
            access.append({
                "table": a["table"],
                "method": a["method"],
                "key": a["key"] or "",
                "rows": rows_total,
                "loops": int(m["loops"]),
                "index_condition": icp.group(1) if icp else "",
            })
    return {"root_ms": float(nodes[0]["t2"]), "access": access, "filters": filters}


def condition_order(condition):
    """Filter 조건에서 주요 술어가 나오는 순서를 짧게 적는다."""
    marks = [
        ("distance", r"st_distance_sphere"),
        ("snapshot_id", r"snapshot_id = "),
        ("latitude BETWEEN", r"latitude between"),
        ("longitude BETWEEN", r"longitude between"),
        ("cl_cd", r"cl_cd (?:=|in)"),
    ]
    found = []
    lower = condition.lower()
    for name, pattern in marks:
        m = re.search(pattern, lower)
        if m:
            found.append((m.start(), name))
    return " → ".join(name for _, name in sorted(found))


def plain_times(container, db, sql):
    body = "\n".join(f"{PLAIN_TAG} {sql}" for _ in range(REPS))
    out = mysql(container, db, body + f"""
SELECT '###';
SELECT TRUNCATE(timer_wait / 1e9, 3) FROM performance_schema.events_statements_history
WHERE thread_id = PS_CURRENT_THREAD_ID() AND sql_text LIKE '{PLAIN_TAG}%' ORDER BY event_id;
""")
    times = [float(x) for x in out.split("###\n", 1)[1].split()]
    if len(times) != REPS:
        raise ValueError(f"일반 실행 시간 {len(times)}개: {times}")
    return times


def counters(container, db, sql):
    status = "SHOW SESSION STATUS LIKE 'Handler_read%';"
    icp = "SELECT name, count FROM information_schema.innodb_metrics WHERE name LIKE 'icp%';"
    out = mysql(container, db, f"""
FLUSH STATUS; {status}
SELECT '###A'; {icp}
SELECT '###S'; FLUSH STATUS; {sql}
SELECT '###B'; {status}
SELECT '###C'; {icp}
""")
    head, rest = out.split("###A\n", 1)
    icp_before, rest = rest.split("###S\n", 1)
    _, rest = rest.split("###B\n", 1)  # 쿼리 결과는 버린다
    after, icp_after = rest.split("###C\n", 1)

    def kv(text):
        return {k: int(v) for k, v in (line.split("\t") for line in text.strip().splitlines() if "\t" in line)}

    overhead = kv(head)  # SHOW STATUS 자체가 올리는 값
    handler = {k: v - overhead.get(k, 0) for k, v in kv(after).items()}
    icp_b, icp_a = kv(icp_before), kv(icp_after)
    return {"handler": handler, "icp": {k: icp_a[k] - icp_b[k] for k in icp_a}}


def measure(container, db, path, plans_out):
    sql = path.read_text(encoding="utf-8").strip().rstrip(";")
    mysql(container, db, sql + ";")  # warm-up
    mysql(container, db, "EXPLAIN ANALYZE " + sql + ";")  # warm-up
    explains = []
    for rep in range(1, REPS + 1):
        text = mysql(container, db, "EXPLAIN ANALYZE " + sql + ";")
        plans_out.write(f"===== {path.stem} rep {rep}\n{text.strip()}\n\n")
        explains.append(parse_plan(text))
    return {
        "query": path.stem,
        "group": path.parent.name,
        "explain": explains,
        "plain_ms": plain_times(container, db, sql + ";"),
        "counters": counters(container, db, sql + ";"),
    }


def global_status(container, db):
    out = mysql(container, db, "SHOW GLOBAL STATUS WHERE Variable_name IN "
                               "('Innodb_buffer_pool_reads', 'Innodb_buffer_pool_read_requests');")
    return {k: int(v) for k, v in (line.split("\t") for line in out.strip().splitlines())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True)
    parser.add_argument("--container", default="exp003-mysql84")
    parser.add_argument("--db", default="hospital_compare")
    parser.add_argument("--sql", nargs="+", required=True, help="쿼리 파일이 든 디렉터리들")
    parser.add_argument("--out", default=str(HERE.parent / "results"))
    args = parser.parse_args()

    out = Path(args.out) / args.phase
    out.mkdir(parents=True, exist_ok=True)
    mysql(args.container, args.db, "SET GLOBAL innodb_monitor_enable = 'module_icp';")
    files = [p for d in args.sql for p in sorted(Path(d).glob("*.sql"))]

    # 모든 쿼리를 한 번씩 돌려 버퍼 풀을 데운 뒤 디스크 읽기 변화량을 잰다
    for p in files:
        mysql(args.container, args.db, p.read_text(encoding="utf-8"))
    before = global_status(args.container, args.db)
    results = []
    with open(out / "plans.txt", "w", encoding="utf-8", newline="\n") as plans:
        for p in files:
            print(f"[{args.phase}] {p.parent.name}/{p.stem}", flush=True)
            results.append(measure(args.container, args.db, p, plans))
    after = global_status(args.container, args.db)

    (out / "results.json").write_text(json.dumps({
        "phase": args.phase,
        "buffer_pool_reads_during_measurement":
            after["Innodb_buffer_pool_reads"] - before["Innodb_buffer_pool_reads"],
        "queries": results,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    with open(out / "runs.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["phase", "group", "query", "rep", "explain_root_ms", "plain_ms", "access", "filter_order"])
        for r in results:
            for i, (e, plain) in enumerate(zip(r["explain"], r["plain_ms"]), start=1):
                access = "; ".join(f"{a['table']}:{a['method']}"
                                   f"{'(' + a['key'] + ')' if a['key'] else ''}={a['rows']:g}" for a in e["access"])
                order = " | ".join(condition_order(f["condition"]) for f in e["filters"])
                w.writerow([args.phase, r["group"], r["query"], i, e["root_ms"], plain, access, order])
    print(f"buffer pool disk reads during measurement: "
          f"{after['Innodb_buffer_pool_reads'] - before['Innodb_buffer_pool_reads']}")


if __name__ == "__main__":
    main()
