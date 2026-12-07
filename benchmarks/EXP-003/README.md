# EXP-003 위치 인덱스 실행 계획 측정 자료

[EXP-003](../../docs/benchmark-results.md#exp-003-반경-조회와-집계-실행-계획)의 1차 측정(병원 위치 조건 쿼리와 `idx_hospital_snapshot_lat_lng`)을 재현하는 SQL, 스크립트, 결과 원본이다. 측정일은 2026-12-08(KST)이다. 요약은 [results/summary.md](results/summary.md)에 있다.

## 실행 환경

| 항목 | 값 |
| --- | --- |
| 코드 | 변경 전 `4b11a4d`(main), 변경 후 `4c85991`(인덱스 추가) |
| 호스트 | Windows 11 Home 10.0.26300, AMD Ryzen 5 7500F(6코어 12스레드), 메모리 31.6GB |
| Docker | Docker Desktop 28.4.0, WSL2 커널 6.6.87.2, VM에 CPU 12·메모리 15.4GiB |
| DB | `mysql:8.4` 이미지(`sha256:85b9bf2e29cf…`), 서버 8.4.11. 컨테이너 1개를 변경 전후에 같이 쓴다. |
| DB 옵션 | `--innodb-buffer-pool-size=512M --performance-schema-consumer-events-statements-history-long=ON --character-set-server=utf8mb4 --collation-server=utf8mb4_0900_ai_ci`. 나머지는 이미지 기본값(페이지 16KB, `REPEATABLE-READ`, `innodb_stats_persistent=ON`, 표본 20페이지, `eq_range_index_dive_limit=200`, `derived_merge=on`, `index_condition_pushdown=on`) |
| 앱(SQL 수집·DDL 확인) | Gradle 툴체인 Microsoft OpenJDK 21.0.9, Spring Boot 4.1.1, Hibernate 7.4.5.Final, Connector/J 9.7.0, `rewriteBatchedStatements=true` |
| 스크립트 | Python 3.11.7(표준 라이브러리만). `docker exec`로 컨테이너 안 `mysql` 클라이언트를 부른다. |

버퍼 풀은 hospital·nonpay_price 데이터와 인덱스(약 200MB)가 모두 들어가도록 512MB로 잡았다. 로컬 개발 DB의 기본값 128MB와 다르다. 각 측정 구간의 `Innodb_buffer_pool_reads` 변화량은 0이었다.

## 데이터

로컬 개발 DB(Windows 서비스 MySQL 8.0.44, `hospital_compare`)를 2026-12-08 06:43 KST에 `mysqldump --single-transaction --no-tablespaces --set-gtid-purged=OFF --default-character-set=utf8mb4 --hex-blob`로 덤프해 컨테이너에 복원했다. 덤프(87MB)는 저장소 밖에 두었다. 개발 DB는 읽기만 했다.

| 출처 | 스냅샷 | 상태 · 기준일 | 행 |
| --- | --- | --- | ---: |
| 병원 목록 | 7 | ACTIVE · 2026-10-03 | 79,867 |
| 병원 목록 | 6 | RETIRED · 2026-10-03 | 79,867 |
| 비급여 | 12 | ACTIVE · 2026-10-03 | 가격 194,022 |

병원 스냅샷마다 좌표가 없는 기관이 8곳 있다. 다른 덤프로 재현하면 스냅샷 ID와 행 수가 달라지므로 SQL의 리터럴도 다시 수집한다.

## 입력

| 구분 | 값 |
| --- | --- |
| 위치 | 강남역(37.4979, 127.0276), 홍천읍 부근(37.6970, 127.8888). 반경 1·5·20km 안 병원은 강남 944·4,931·25,400곳, 홍천 29·52·88곳(실행 계획에서 거리 조건을 통과한 행) |
| 반경 | 1,000·5,000·20,000m(API 최대값) |
| 병원 반경 조회 | 기본(`LIMIT 500`), 종별 `clCd=31`(의원, 가장 많은 종별), `openNow=true`(병원급 7개 코드 `IN`, `LIMIT` 없음) |
| 주변 가격 조회 | `PDZ010000`(가격 공개 3,906곳, 최다), `HE1110000`(1,020곳, 빠른 선택 항목 중 최소) |
| 부수 효과 | `countBySnapshot`, `findRegions`, `findDetailTargets`, `countUnmatchedYkiho`, 정리 `DELETE`(실행 계획) |

## SQL 수집

애플리케이션 SQL은 손으로 옮기지 않았다. 변경 전 코드로 앱을 컨테이너에 연결하고 조합별 API를 한 번씩 호출한 뒤 `mysql.general_log`에서 위치 쿼리를 뽑았다. Connector/J 기본 설정(클라이언트 측 Prepared Statement)은 바인딩 값을 리터럴로 넣은 문장을 보내므로, 저장한 SQL이 서버가 받은 문장 그대로다.

```text
GET /api/hospitals?lat={lat}&lng={lng}&radius={r}                 → sql/location/*-base.sql
GET /api/hospitals?lat={lat}&lng={lng}&radius={r}&clCd=31         → *-clcd.sql
GET /api/hospitals?lat={lat}&lng={lng}&radius={r}&openNow=true    → *-opennow.sql
GET /api/noncovered/prices?itemCd={item}&lat={lat}&lng={lng}&radius={r} → *-price-{item}.sql
```

`scripts/split_captured.py`가 호출 순서대로 파일 이름을 붙이고 내용(종별·`LIMIT`·항목·반경)을 확인한다. 같은 스크립트가 진단 변형도 만든다. 진단 변형은 애플리케이션 SQL이 아니다.

| 디렉터리 | 내용 |
| --- | --- |
| `sql/location` | 실제 위치 쿼리 30개 |
| `sql/diagnostic` | 기본 쿼리에서 박스만 뺀 `nobox`, 바깥 거리 조건만 뺀 `nodist`. 변경 전후 모두 측정 |
| `sql/diagnostic-after` | 거리 조건을 박스 뒤로 옮긴 `innerdist`, 강남 20km 인덱스 강제 `force`. 인덱스가 있어야 실행된다 |
| `sql/side-effects` | `snapshot_id`로 시작하는 기존 hospital 쿼리 |
| `sql/strip_counts_sggu.sql` | 시군구 중심점 259곳의 위도 띠·경도 띠·박스 행 수(컬럼 순서 대안 비교) |

## 절차

비밀번호는 셸 환경 변수 `MYSQL_PWD`로만 넘긴다. 아래 명령의 값은 예시다.

```bash
docker run -d --name exp003-mysql84 -e MYSQL_ROOT_PASSWORD="$MYSQL_PWD" -e MYSQL_DATABASE=hospital_compare -p 3307:3306 mysql:8.4 \
  --innodb-buffer-pool-size=512M --performance-schema-consumer-events-statements-history-long=ON \
  --character-set-server=utf8mb4 --collation-server=utf8mb4_0900_ai_ci
docker exec -i -e MYSQL_PWD exp003-mysql84 mysql -uroot hospital_compare < dump.sql
docker exec -e MYSQL_PWD exp003-mysql84 mysql -uroot hospital_compare -e "ANALYZE TABLE hospital, nonpay_price, nonpay_item, snapshot"

# 1) 변경 전 코드로 SQL 수집: general_log를 켜고 앱(DB_URL=jdbc:mysql://localhost:3307/hospital_compare)을 띄워 위 API 호출
#    → SELECT to_base64(argument) ... WHERE argument LIKE '%ST_Distance_Sphere%' ORDER BY event_time 결과를 captured.b64로 저장
python -I scripts/split_captured.py captured.b64 sql

# 2) 변경 전 측정
python -I scripts/measure.py --phase before --sql sql/location sql/diagnostic sql/side-effects
python -I scripts/load_cost.py --phase before --work <저장소 밖 디렉터리>

# 3) 같은 덤프로 DB를 다시 복원하고 ANALYZE → 변경 후 코드로 앱을 띄워 ddl-auto=update가 인덱스를 만드는지 확인
python -I scripts/index_build.py --phase after      # 같은 DDL로 DROP→CREATE 5회, ANALYZE, 크기 기록

# 4) 변경 후 측정
python -I scripts/measure.py --phase after --sql sql/location sql/diagnostic sql/side-effects
python -I scripts/measure.py --phase after-diagnostic --sql sql/diagnostic-after
python -I scripts/load_cost.py --phase after --work <저장소 밖 디렉터리>
python -I scripts/summarize.py
```

`measure.py`는 쿼리마다 warm-up(본 쿼리 1회, `EXPLAIN ANALYZE` 1회) 뒤 `EXPLAIN ANALYZE` 5회, 일반 실행 5회, 카운터 1회를 실행한다. 시작 전에 전체 쿼리를 한 번씩 돌려 버퍼 풀을 데운다.

| 지표 | 출처 |
| --- | --- |
| 접근 방식, 읽은 행 | `EXPLAIN ANALYZE` 접근 노드의 이름과 `rows × loops`. 인덱스 범위 접근에서는 ICP를 통과해 서버로 올라온 행이다. |
| 실행 시간 | `EXPLAIN ANALYZE` 루트 노드의 마지막 행 시각(ms). 일반 실행은 `performance_schema.events_statements_history.TIMER_WAIT`(결과 전송 포함) |
| Filter 순서 | `Filter:` 노드의 조건 문자열에서 주요 술어가 나오는 순서 |
| ICP 시도·통과 | `information_schema.innodb_metrics`의 `icp_attempts`·`icp_match` 변화량(`module_icp`를 켠다). 시도는 범위 끝을 확인한 항목 1개를 포함한다. |
| 핸들러 | 세션 `Handler_read_*` 변화량. `SHOW STATUS` 자체가 올리는 값을 뺀다. |

`load_cost.py`는 스냅샷 7의 행을 id 순서대로 스냅샷 900에 다시 넣는다. 1,000행을 묶은 다중 행 `INSERT … AS new ON DUPLICATE KEY UPDATE`(실제 `HospitalUpsertRepository` 문장을 `rewriteBatchedStatements`가 묶은 형태) 80문장을 문장마다 자동 커밋한다. 이어서 `DELETE FROM hospital WHERE snapshot_id = 900`을 실행하고 purge가 끝나기를 기다린다. warm-up 1회 뒤 5회 기록한다. API 호출과 검증은 포함하지 않는다.

## 결과 파일

| 파일 | 내용 |
| --- | --- |
| `results/<phase>/plans.txt` | 쿼리별 `EXPLAIN ANALYZE` 5회 원문 |
| `results/<phase>/runs.csv` | 반복별 루트 시간, 일반 실행 시간, 접근 방식, Filter 순서 |
| `results/<phase>/results.json` | 위 값과 카운터(핸들러·ICP)를 합친 원본 |
| `results/<phase>/load_cost.csv`, `load_cost_plans.txt` | 적재·정리 시간과 적재 직후(24만 행) `COUNT`·`DELETE` 실행 계획 |
| `results/after/index_build.csv`, `index_size.tsv` | 인덱스 생성 5회 시간, `innodb_index_stats` 크기 |
| `results/after/delete_plans.txt` | 측정 후(16만 행) 스냅샷 6·7과 행이 없는 스냅샷의 정리 `DELETE` 실행 계획 |
| `results/strip_counts.tsv`, `strip_counts_sggu.tsv` | 측정 위치와 시군구 중심점의 위도 띠·경도 띠·박스 행 수 |
| `results/summary.md` | `summarize.py`가 만든 변경 전후 비교표 |

`ddl-auto=update`가 실행한 DDL과 시간은 general log와 `events_statements_history_long`에서 확인해 [벤치마크 기록](../../docs/benchmark-results.md#exp-003-반경-조회와-집계-실행-계획)에 옮겼다. 덤프, 앱 로그, 컨테이너 비밀번호는 저장소에 넣지 않았다.
