"""EXP-003 인덱스 생성 시간과 크기.

ddl-auto=update가 실행한 DDL과 같은 문장으로 DROP → CREATE를 반복한다. 마지막에는 인덱스가 남는다.
시간은 performance_schema.events_statements_history의 CREATE INDEX TIMER_WAIT다.
끝으로 ANALYZE TABLE을 실행하고 인덱스 크기(innodb_index_stats, information_schema.tables)를 기록한다.

사용: MYSQL_PWD=... python -I index_build.py --phase after
"""
import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # 결과 디렉터리 옆에 __pycache__를 남기지 않는다
sys.path.insert(0, str(HERE))
from load_cost import mysql  # noqa: E402

INDEX ="idx_hospital_snapshot_lat_lng"
CREATE = f"create index {INDEX} on hospital (snapshot_id, latitude, longitude)"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", default="after")
    parser.add_argument("--container", default="exp003-mysql84")
    parser.add_argument("--db", default="hospital_compare")
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--out", default=str(HERE.parent / "results"))
    args = parser.parse_args()
    c, db = args.container, args.db
    out = Path(args.out) / args.phase
    out.mkdir(parents=True, exist_ok=True)

    times = []
    for rep in range(1, args.reps + 1):
        result = mysql(c, db, f"""
DROP INDEX {INDEX} ON hospital;
/* exp003-index */ {CREATE};
SELECT '###';
SELECT TRUNCATE(timer_wait / 1e9, 1) FROM performance_schema.events_statements_history
WHERE thread_id = PS_CURRENT_THREAD_ID() AND sql_text LIKE '/* exp003-index */%' ORDER BY event_id DESC LIMIT 1;
""")
        ms = float(result.split("###\n", 1)[1].strip())
        times.append(ms)
        print(f"[{args.phase}] create index rep {rep}: {ms} ms", flush=True)

    sizes = mysql(c, db, f"""
ANALYZE TABLE hospital;
SELECT '###';
SELECT index_name, stat_name, stat_value, stat_value * @@innodb_page_size AS bytes
FROM mysql.innodb_index_stats
WHERE database_name = DATABASE() AND table_name = 'hospital' AND stat_name IN ('size', 'n_leaf_pages')
ORDER BY index_name, stat_name;
SELECT 'table', table_rows, data_length, index_length FROM information_schema.tables
WHERE table_schema = DATABASE() AND table_name = 'hospital';
""").split("###\n", 1)[1]

    with open(out / "index_build.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["phase", "rep", "create_index_ms"])
        for rep, ms in enumerate(times, start=1):
            w.writerow([args.phase, rep, ms])
    (out / "index_size.tsv").write_text(
        "index_name\tstat_name\tstat_value\tbytes\n" + sizes, encoding="utf-8", newline="\n")
    print(sizes)


if __name__ == "__main__":
    main()
