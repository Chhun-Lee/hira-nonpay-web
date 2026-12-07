"""EXP-003 적재·정리 비용. API 호출 없이 DB 단계만 잰다.

ACTIVE 병원 스냅샷의 행을 원래 적재 순서(id 순)대로 다른 snapshot_id(기본 900)로 다시 넣는다.
문장은 HospitalUpsertRepository의 UPSERT를 rewriteBatchedStatements=true가 만드는 형태로 재현한다:
1,000행을 다중 행 VALUES 하나로 묶은 INSERT … AS new ON DUPLICATE KEY UPDATE, 문장마다 자동 커밋(페이지당 트랜잭션 하나).
이어서 정리기와 같은 DELETE FROM hospital WHERE snapshot_id = ?로 지운다.

반복마다: 적재 → (24만 행 상태의 COUNT·DELETE 실행 계획 기록) → 삭제 → purge 대기. Warm-up 1회는 기록하지 않는다.
시간은 performance_schema의 문장별 TIMER_WAIT 합이다(서버 실행 시간, 클라이언트 전송 대기 제외).

사용: MYSQL_PWD=... python -I load_cost.py --phase before --work <저장소 밖 작업 디렉터리>
"""
import argparse
import csv
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COLUMNS = ("ykiho, snapshot_id, name, cl_cd, cl_cd_nm, sido_cd, sido_cd_nm, sggu_cd, sggu_cd_nm, "
           "emdong_nm, address, phone, established_date, latitude, longitude, doctor_count")
UPDATE = """ON DUPLICATE KEY UPDATE
    name = new.name, cl_cd = new.cl_cd, cl_cd_nm = new.cl_cd_nm,
    sido_cd = new.sido_cd, sido_cd_nm = new.sido_cd_nm, sggu_cd = new.sggu_cd, sggu_cd_nm = new.sggu_cd_nm,
    emdong_nm = new.emdong_nm, address = new.address, phone = new.phone,
    established_date = new.established_date, latitude = new.latitude, longitude = new.longitude,
    doctor_count = new.doctor_count"""
LOAD_TAG = "/* exp003-load */"
DELETE_TAG = "/* exp003-delete */"


def mysql(container, db, sql, check=True):
    cmd = ["docker", "exec", "-i", "-e", "MYSQL_PWD", container,
           "mysql", "-uroot", "--comments", "-N", "-B", "-r", "--default-character-set=utf8mb4", db]
    proc = subprocess.run(cmd, input=sql.encode("utf-8"), capture_output=True)
    if check and proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace"))
    return proc.stdout.decode("utf-8", "replace")


def build_load_sql(container, db, source, target, batch):
    """원본 행을 SQL 리터럴 튜플로 받아 batch 행씩 다중 행 INSERT로 묶는다."""
    tuples = mysql(container, db, f"""
SELECT CONCAT('(', QUOTE(ykiho), ', {target}, ', QUOTE(name), ', ', QUOTE(cl_cd), ', ', QUOTE(cl_cd_nm), ', ',
              QUOTE(sido_cd), ', ', QUOTE(sido_cd_nm), ', ', QUOTE(sggu_cd), ', ', QUOTE(sggu_cd_nm), ', ',
              QUOTE(emdong_nm), ', ', QUOTE(address), ', ', QUOTE(phone), ', ', QUOTE(established_date), ', ',
              IFNULL(latitude, 'NULL'), ', ', IFNULL(longitude, 'NULL'), ', ', IFNULL(doctor_count, 'NULL'), ')')
FROM hospital WHERE snapshot_id = {source} ORDER BY id;
""").splitlines()
    statements = []
    for i in range(0, len(tuples), batch):
        values = ",\n".join(tuples[i:i + batch])
        statements.append(f"{LOAD_TAG} INSERT INTO hospital ({COLUMNS})\nVALUES {values} AS new\n{UPDATE};")
    return "\n".join(statements) + "\n", len(tuples), len(statements)


def timed(container, db, body, tag, table):
    out = mysql(container, db, body + f"""
SELECT '###';
SELECT COUNT(*), TRUNCATE(SUM(timer_wait) / 1e9, 3), TRUNCATE((MAX(timer_end) - MIN(timer_start)) / 1e9, 3)
FROM performance_schema.{table}
WHERE thread_id = PS_CURRENT_THREAD_ID() AND sql_text LIKE '{tag}%';
""")
    count, total_ms, wall_ms = out.split("###\n", 1)[1].split()
    return int(count), float(total_ms), float(wall_ms)


def wait_purge(container, db, limit=200, timeout=120):
    start = time.time()
    while time.time() - start < timeout:
        out = mysql(container, db, "SELECT count FROM information_schema.innodb_metrics "
                                   "WHERE name = 'trx_rseg_history_len';")
        if int(out.strip()) <= limit:
            return int(out.strip())
        time.sleep(1)
    raise TimeoutError("purge가 끝나지 않았다")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True)
    parser.add_argument("--work", required=True, help="생성한 적재 SQL을 둘 저장소 밖 디렉터리")
    parser.add_argument("--container", default="exp003-mysql84")
    parser.add_argument("--db", default="hospital_compare")
    parser.add_argument("--source", type=int, default=7)
    parser.add_argument("--target", type=int, default=900)
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--out", default=str(HERE.parent / "results"))
    args = parser.parse_args()
    c, db = args.container, args.db

    exists = mysql(c, db, f"SELECT COUNT(*) FROM hospital WHERE snapshot_id = {args.target};").strip()
    if exists != "0":
        raise SystemExit(f"snapshot_id {args.target} 행이 이미 있다: {exists}")
    load_sql, rows, statements = build_load_sql(c, db, args.source, args.target, args.batch)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    (work / "load.sql").write_text(load_sql, encoding="utf-8", newline="\n")
    print(f"load statements: {statements}, rows: {rows}, bytes: {len(load_sql.encode())}")

    out = Path(args.out) / args.phase
    out.mkdir(parents=True, exist_ok=True)
    plans = []
    results = []
    for rep in range(0, args.reps + 1):  # 0은 warm-up
        wait_purge(c, db)
        n, load_ms, load_wall_ms = timed(c, db, load_sql, LOAD_TAG, "events_statements_history_long")
        assert n == statements, (n, statements)
        loaded = int(mysql(c, db, f"SELECT COUNT(*) FROM hospital WHERE snapshot_id = {args.target};").strip())
        assert loaded == rows, (loaded, rows)
        if rep == 1:
            plans.append(mysql(c, db, f"""
SELECT 'EXPLAIN ANALYZE SELECT COUNT(*) FROM hospital WHERE snapshot_id = {args.target}';
EXPLAIN ANALYZE SELECT COUNT(*) FROM hospital WHERE snapshot_id = {args.target};
SELECT 'EXPLAIN DELETE FROM hospital WHERE snapshot_id = {args.target}';
SELECT 'id\tselect_type\ttable\tpartitions\ttype\tpossible_keys\tkey\tkey_len\tref\trows\tfiltered\tExtra';
EXPLAIN DELETE FROM hospital WHERE snapshot_id = {args.target};
SELECT 'EXPLAIN DELETE FROM hospital WHERE snapshot_id = {args.source}';
SELECT 'id\tselect_type\ttable\tpartitions\ttype\tpossible_keys\tkey\tkey_len\tref\trows\tfiltered\tExtra';
EXPLAIN DELETE FROM hospital WHERE snapshot_id = {args.source};
SELECT 'snapshot_id\trows';
SELECT snapshot_id, COUNT(*) FROM hospital GROUP BY snapshot_id ORDER BY snapshot_id;
"""))
        n, delete_ms, _ = timed(c, db, f"{DELETE_TAG} DELETE FROM hospital WHERE snapshot_id = {args.target};",
                                DELETE_TAG, "events_statements_history")
        assert n == 1
        print(f"[{args.phase}] rep {rep}: load {load_ms:.1f} ms (wall {load_wall_ms:.1f}), delete {delete_ms:.1f} ms",
              flush=True)
        if rep > 0:
            results.append((rep, load_ms, load_wall_ms, delete_ms))
    wait_purge(c, db)

    with open(out / "load_cost.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["phase", "rep", "rows", "statements", "load_sum_ms", "load_wall_ms", "delete_ms"])
        for rep, load_ms, load_wall_ms, delete_ms in results:
            w.writerow([args.phase, rep, rows, statements, load_ms, load_wall_ms, delete_ms])
    (out / "load_cost_plans.txt").write_text(
        f"테이블 상태: 기존 행에 snapshot_id {args.target}({rows}행)을 적재한 직후(첫 측정 반복)\n\n" + "\n".join(plans),
        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
