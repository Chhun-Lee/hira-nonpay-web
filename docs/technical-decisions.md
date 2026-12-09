# 기술적 의사결정 기록 (ADR)

상태는 `Proposed`(검토 중), `Accepted`(채택), `Rejected`(기각), `Superseded`(후속 ADR로 대체)를 사용한다. 기존 ADR을 대체할 때는 번호, 변경일, 결정이 바뀐 이유와 후속 ADR 링크를 남긴다. 최초 작성일은 문서화 날짜이며 실제 변경 이력은 커밋으로 추적한다. 아래 검증 항목에서 테스트의 존재와 성능 측정은 각각 근거를 표시한다.

## ADR-001 고정 스레드 풀을 사용한 외부 API 병렬 수집

- **작성일 · 수정일** 2026-12-06 · 2026-12-09
- **상태** Accepted
- **문제와 배경** 약 8만 건의 병원 목록을 여러 페이지로 수집해야 한다. 2026-10-03 실측 이력에는 페이지 크기에 따른 호출 횟수 차이와 짧은 읽기 제한에서 재시도가 잦았던 상황이 기록돼 있다. [과거 수집 기록](benchmark-results.md#exp-000-전국-병원-목록-수집-탐색-기록)
- **요구사항 및 제약** 외부 API 동시 요청은 최대 4개다. 서비스별 초당 호출 간격도 지키고, 재시도 후에도 한 작업이 실패하면 남은 작업을 중단해 이전 ACTIVE를 유지한다. 고정 스레드 풀이 확정된 프로젝트 조건이다.

### 원인과 내부 동작

- 외부 API 호출, 재시도 대기, 검증, DB 저장을 워커 한 개가 순서대로 수행한다. 오케스트레이션 스레드는 페이지·기관 작업을 만들고 완료 순서로 `Future.get()`을 호출해 뒤에 제출된 작업의 실패도 감지한다. 실패 시 보관한 Future를 취소하고 풀 종료까지 기다린다. 인터럽트 응답성에 따라 실제 종료 시간이 달라질 수 있다. [Java 21 CompletionService](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/CompletionService.html)
- 풀 크기는 API 동시 요청 수의 상한이면서 DB 저장과 백오프를 포함한 작업 전체에 적용된다. `RateLimiter`는 시도 사이의 예약 간격을 제어한다. 워커가 DB를 저장하는 동안에는 API 동시 요청이 상한보다 적어질 수 있다. 관문의 `Semaphore`는 풀과 같은 상한을 중복으로 걸고 있어 제거했다. [ADR-004](#adr-004-외부-api-동시-요청-상한을-수집기-고정-풀-크기로-보장)
- Java Memory Model의 Happens-Before 관계에서 작업 제출 전 쓰기는 워커 시작 후에, 완료한 워커의 쓰기는 대응하는 `Future.get()` 이후에 보인다. 이 가시성 관계와 별개로 여러 워커가 동시에 쓰는 카운터에는 원자적 갱신이 필요하다. 코드에서 `AtomicInteger`는 행 수와 같이 원자적 증가가 필요한 값, `LongAdder`는 호출·시간 합계에 쓰인다. 진행 중 읽는 `LongAdder.sum()`은 동시 갱신 전체를 포함하는 원자적 스냅샷으로 사용할 수 없다. `ConcurrentHashMap`과 키 집합은 항목별 수신 수·가격 존재 여부·진료과목 수신 기관에 사용하며, 여러 자료구조에 걸친 갱신은 개별 연산이다. 오케스트레이션에서만 사용하는 `HashSet`과 작업 내부의 파싱 결과는 각 실행 스레드에 한정된다. [Java 21 ExecutorService](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ExecutorService.html) · [LongAdder](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/atomic/LongAdder.html)
- `Executors.newFixedThreadPool`은 공유 무제한 작업 큐를 쓴다. 구현은 작업 목록, 제출용 큐, Future를 함께 보관한다. 작업 수가 커지면 대기 작업과 객체가 늘 수 있다. Bounded Queue를 쓰는 방안에는 용량에 도달했을 때 생산자가 대기하거나 제출량을 제한하는 Backpressure 정책이 함께 필요하다. [Java 21 Executors](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/Executors.html)

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 사항 |
| --- | --- | --- |
| 현재 고정 풀과 완료 순서 처리 유지 | 제한된 워커 수, 단계별 실패 감지, 현재 동작과 호환 | 백오프와 DB 적재에 워커를 점유하고 대기 큐가 증가할 수 있다. |
| 고정 풀에서 완료 건만큼 다음 작업 제출 또는 Bounded Queue와 Backpressure 적용 | 대기 작업과 Future 보유량을 제한할 수 있다. | 단계별 선행 작업, 제출 차단·거절, 인터럽트, 첫 실패 이후 제출 중단을 함께 검증해야 한다. |
| 작업별 결과를 돌려주고 오케스트레이션에서 집계하는 Thread Confinement | 공유 카운터와 맵을 줄이고 집계 책임을 명확히 할 수 있다. | 부분 실패 시 지표 처리와 진행 로그 방식이 달라지며 결과 객체 보유량이 늘 수 있다. |
| API와 DB 저장 실행 단계 분리 | API 대기와 DB 점유를 독립적으로 관찰·제어할 수 있다. | 전송 버퍼, Backpressure, 실패 전파 및 DB 커넥션 상한 관리가 필요하다. |

**최종 선택과 근거**는 프로젝트 제약과 커밋 `d2e74dd`에 따라 고정 플랫폼 스레드 풀을 유지하는 것이다. 설정상 풀 크기는 4이고 이 크기가 서비스별 API 동시 요청 상한이다. 동일 워커 안에서 HTTP를 마친 다음 저장 트랜잭션을 시작한다. 기존 변경 이력은 제한된 동시성에서 단순한 풀과 소수의 재시도에서 발생하는 워커 대기를 감수한 근거를 남겼다. 집계 구조와 제출 방식의 성능 비교 자료는 확인되지 않았다. [트랜잭션 경계](architecture.md#트랜잭션과-jdbc-batch)

**검증 방법과 결과**는 `FailFastTasksTest`의 풀 상한, `CollectorConcurrencyTest`의 수집기별 API 동시 요청 상한, `HiraCallGateTest`의 재시도, `HospitalCollectorCancellationTest`의 강제 실패와 요청 취소 시나리오를 기준으로 한다. 워커 종료 지연과 큐·Heap의 현재 측정은 [EXP-001](benchmark-results.md#exp-001-고정-풀-수집의-기준선과-실패-종료)에서 진행할 계획이다.

**재검토 조건**은 최대 대기 작업 또는 Heap·GC의 증가, 실패 감지와 종료 사이의 긴 지연, API·DB 단계의 병목이 반복 관측되는 경우다. 비교 중에도 동시 요청 상한을 유지한다. 풀 크기를 API 동시 요청 수와 다르게 두는 방안(API·DB 단계 분리 포함)은 [ADR-004](#adr-004-외부-api-동시-요청-상한을-수집기-고정-풀-크기로-보장)를 함께 재검토한다.

**관련 코드와 테스트**는 [FailFastTasks](../src/main/java/dev/chhun/hospitalcompare/collector/service/FailFastTasks.java), [HiraCallGate](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraCallGate.java), [FailFastTasksTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/FailFastTasksTest.java), [CollectorConcurrencyTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/CollectorConcurrencyTest.java), [HiraCallGateTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraCallGateTest.java), [HospitalCollectorCancellationTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/HospitalCollectorCancellationTest.java)에 있다.

## ADR-002 JDBC Batch Upsert와 스냅샷 게시

- **작성일 · 수정일** 2026-12-06 · 2026-12-06
- **상태** Accepted
- **문제와 배경** 페이지 단위 적재 중 실패하거나 같은 업무 키의 행이 다시 와도 이전 공개 데이터를 유지해야 한다. HIRA 출처별 수집 시점이 달라 가격 데이터에는 기관 이름과 좌표를 복제하지 않고 조회 때 결합한다. 게시 구조는 `eab5fae`, 출처 분리는 `c8d7593`, 비급여 upsert와 삭제 단위 근거는 `32326ef` 및 정리기 주석에 남아 있다.
- **요구사항 및 제약** API 대기 중 저장 트랜잭션을 열어 두지 않고, 데이터 적재와 게시의 실패 범위를 구분한다. 조회 결과는 출처별 ACTIVE만 사용한다. 한 번에 수집기 하나를 실행한다.

### 원인과 내부 동작

`JdbcTemplate.batchUpdate`에 바인딩할 행을 묶고 MySQL `ON DUPLICATE KEY UPDATE`로 유니크 키 충돌 시 기존 행을 갱신한다. 동일한 스냅샷에 같은 입력을 재적재하면 아래 키로 중복 데이터 행을 만들지 않는다. 변경된 입력은 갱신되고, 품질 이슈 INSERT에는 같은 멱등성이 적용되지 않는다. 수집기를 재실행하면 새 스냅샷을 만들어 처음부터 수집한다. [MySQL Upsert](https://dev.mysql.com/doc/refman/8.4/en/insert-on-duplicate.html)

| 적재 데이터 | 유니크 키 |
| --- | --- |
| 병원 | `(ykiho, snapshot_id)` |
| 비급여 항목 | `(snapshot_id, npay_cd)` |
| 비급여 가격 | `(snapshot_id, npay_cd, ykiho)` |
| 비급여 통계 | `(snapshot_id, npay_cd, dimension, dim_key)` |
| 병원 세부정보 | `(snapshot_id, ykiho)` |
| 진료과목 | `(snapshot_id, ykiho, subject_code)` |

논리적 Staging은 조회용과 같은 테이블에 `snapshot_id`가 다른 행을 기록한다. 워커의 저장 호출과 오케스트레이션의 상태 전환에는 별도의 트랜잭션이 적용된다. Spring의 명령형 트랜잭션은 호출 스레드에 바인딩되므로 오케스트레이션에서 열어도 다른 워커의 저장까지 전파되지 않는다. 일부 적재가 커밋된 뒤 실패해도 이전 ACTIVE를 조회하며, 실패 스냅샷의 행은 정리 대상으로 남는다. 동일 출처의 두 상태를 바꾸는 단일 커밋이 게시 단위다. [Spring @Transactional](https://docs.spring.io/spring-framework/docs/current/javadoc-api/org/springframework/transaction/annotation/Transactional.html)

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 사항 |
| --- | --- | --- |
| 현재 JDBC Batch와 출처별 스냅샷 유지 | SQL과 유니크 키의 동작을 직접 관리하고 이미 공개된 버전과 적재 중 부분 실패를 격리한다. | SQL이 MySQL에 의존하며 메타데이터, 최신 RETIRED, 정리 대상 행을 관리해야 한다. |
| JPA 방식으로 저장 | 엔티티 매핑과 생명주기 로직을 재사용할 수 있다. | 영속성 컨텍스트 관리와 flush·clear 설계가 필요하다. 현재 엔티티의 IDENTITY 키에서 Hibernate의 일반 엔티티 INSERT batching에는 제약이 있으며, 키 충돌 시 갱신 동작도 별도로 설계해야 한다. [Hibernate JDBC batching](https://docs.hibernate.org/orm/7.1/userguide/html_single/Hibernate_User_Guide.html#batch) |
| 페이지보다 작은 JDBC 쓰기 청크 적용 | 한 저장 단위가 유지하는 행·잠금 범위를 줄일 수 있다. | DB 왕복과 커밋이 늘 수 있어 트랜잭션 단위와 게이트 집계 시점을 함께 결정해야 한다. |
| Spring Batch의 Chunk 및 JobRepository 도입 | 재시작 체크포인트와 단계별 실행 이력을 모델링할 수 있다. | 기존 단발 Runner와 STAGE 모델을 연동하고 배치 메타데이터를 운영해야 한다. 현재 재시작 주기와 비용을 먼저 확인한다. |

**최종 선택과 근거**는 기존 유니크 키 기반 JDBC Batch Upsert와 논리적 Staging을 운영 기준선으로 기록하는 것이다. 설계 이력에서 가격 행의 멱등 upsert와 출처별 게시 근거를 확인했다. 최초 JDBC/JPA 비교나 쓰기 청크의 최적값을 보여주는 자료는 확인되지 않았다. 페이지 기본값과 비급여 삭제 크기는 목적이 다르다. 쓰기 청크를 비교할 때는 고정 입력으로 처리량, 커밋 시간, 잠금과 실패 후 잔여 행을 측정한다. [현재 경계](architecture.md#트랜잭션과-jdbc-batch)

**검증 방법과 결과**는 동일 키 재적재, 이전 ACTIVE 보존, 출처별 상태 전환, 정리 실패 시 결과를 검증하는 기존 테스트에서 확인할 수 있다. 대량 적재 성능과 전환 도중 독립 연결에서의 가시성 확인은 [EXP-002](benchmark-results.md#exp-002-jdbc-batch-적재와-게시-정합성) 계획에 남긴다.

**재검토 조건**은 대량 적재·삭제가 지속적으로 DB 자원을 점유하거나, 중간 재시작과 중복 수집 실행 제어가 운영 요구로 확인되는 경우다. 이때 청크 크기, 실행 락·DB 상태 제약, Spring Batch를 각각의 문제에 맞춰 논의한다.

**관련 코드와 테스트**는 [HospitalUpsertRepository](../src/main/java/dev/chhun/hospitalcompare/hospital/repository/HospitalUpsertRepository.java), [NonpayPriceRepository](../src/main/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayPriceRepository.java), [NonpayRowCleaner](../src/main/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayRowCleaner.java), [SnapshotService](../src/main/java/dev/chhun/hospitalcompare/snapshot/service/SnapshotService.java), [HospitalUpsertRepositoryTest](../src/test/java/dev/chhun/hospitalcompare/hospital/repository/HospitalUpsertRepositoryTest.java), [SnapshotServiceTest](../src/test/java/dev/chhun/hospitalcompare/snapshot/service/SnapshotServiceTest.java), [NonpayCollectorResilienceTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/NonpayCollectorResilienceTest.java)에 있다.

## ADR-003 위치 검색과 집계의 성능 개선 조건

- **작성일 · 수정일** 2026-12-06 · 2026-12-08
- **상태** Accepted(병원 위치 인덱스 `idx_hospital_snapshot_lat_lng`). 항목별 공개 수 사전 집계 같은 집계 개선은 측정 전이라 결정하지 않았다.
- **문제와 배경** 반경 검색은 후보 범위와 좌표 분포에 따라 조인·거리 계산·정렬 비용이 달라질 수 있다. 항목 검색의 공개 기관 수와 가격 비교의 전체 반경 기준값에도 계산 비용이 있다. 2026-12-08 [EXP-003 1차 측정](benchmark-results.md#1차-측정-병원-위치-조건-쿼리와-위치-인덱스)에서 병원 반경 조회는 위치·반경과 관계없이 두 스냅샷의 159,734행을 모두 읽었다. 1km 조회도 58.7~75.6ms가 걸렸다.
- **요구사항 및 제약** 반경 밖 제외, 정렬 순서, ACTIVE 범위, `openNow` 필터 전 기준값 의미를 유지한다. 저장·삭제 비용과 데이터 정합성도 함께 비교한다. 유니크 키 `(ykiho, snapshot_id)`는 upsert와 비급여 가격·상세의 ykiho 조인에 쓰므로 유지한다.

### 원인과 내부 동작

`BoundingBox`는 위·경도 범위로 후보를 정하고 `ST_Distance_Sphere`는 원 안의 구면 거리를 판정한다. 변경 전 hospital의 보조 인덱스는 유니크 키 `(ykiho, snapshot_id)` 하나였다. 반경 조건과 `snapshot_id` 조건은 이 키의 왼쪽 접두사에 맞지 않아 반경 조회 18개가 모두 테이블 스캔이었다. 비급여 가격의 `(snapshot_id, npay_cd, ykiho)`는 항목 단위 조회에, `idx_nonpay_price_snapshot_ykiho`는 병원별 가격의 조회 조건에 대응한다. [MySQL 복합 인덱스](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html)

반경 SQL은 안쪽 파생 테이블에서 박스와 종별 조건을 걸고, 바깥에서 `distance <= 반경`을 건다. MySQL은 이 파생 테이블을 바깥 쿼리에 병합한다(`derived_merge=on`). MySQL 8.4.11의 병합된 Filter는 `snapshot_id → 거리 → 위도 → 경도` 순서였다. 테이블 스캔에서는 박스가 거리 계산 횟수를 줄이지 못했다. 박스를 빼도 시간이 같았고, 거리 조건만 빼면 1km에서 10~13ms 줄었다. 외부 점검(8.0.46, 합성 데이터)에서 나온 이 순서는 프로젝트 환경에서 측정으로 확인했다. [파생 테이블 병합](https://dev.mysql.com/doc/refman/8.4/en/derived-table-optimization.html)

`(snapshot_id, latitude, longitude)` B+Tree의 항목은 `snapshot_id`, 위도, 경도 순으로 정렬된다. `snapshot_id` 등호 다음의 위도 범위까지는 연속 구간으로 찾는다. 위도 값이 다른 항목 사이에서 경도는 정렬돼 있지 않으므로, 경도 범위는 B+Tree 탐색 구간을 좁히지 못한다. 실행 계획은 세 열을 모두 `range` 조건으로 표시하지만, 강남역 1km에서 B+Tree를 읽은 항목 수(ICP 시도 4,695)는 위도 띠 4,694행과 같았다. 경도 조건은 Index Condition Pushdown(ICP)으로 스토리지 엔진이 인덱스 항목 단계에서 평가했다. 거리 식도 인덱스 열인 위도·경도만 참조하므로 함께 ICP로 내려갔다. 그래서 거리 계산은 위도 띠의 항목마다 일어나고, 클러스터 인덱스의 행 조회는 원 안의 944행에만 일어났다. [range 최적화](https://dev.mysql.com/doc/refman/8.4/en/range-optimization.html) · [ICP](https://dev.mysql.com/doc/refman/8.4/en/index-condition-pushdown-optimization.html)

인덱스 사용은 비용 기반으로 정해진다. 강남역 20km는 위도 띠가 스냅샷의 43%(34,607행)여서 옵티마이저가 테이블 스캔을 유지했다. 주변 가격 조회는 항목의 가격 행 수와 위치 범위의 추정 행 수를 비교해 먼저 읽을 테이블을 정했다.

항목 검색은 SQL에서 공개 병원 수를 집계한다. 반경 기준값은 요청별 반경 후보 전체를 사용해 애플리케이션에서 계산한다. 전국·시도·종별 기준값은 HIRA가 제공한 집계를 스냅샷에 적재해 조회한다. 고정된 항목별 공개 수는 사전 집계 후보지만, 가변 중심·반경은 사전 집계에서 동일한 의미를 유지할 수 있는지 따로 검토해야 한다. [조회 구조](architecture.md#db-조회)

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 결과 | 판단 |
| --- | --- | --- | --- |
| 현행 유지(위치 인덱스 없음) | 스키마와 적재 비용이 바뀌지 않는다. | 측정한 병원 반경 조회 18개가 모두 159,734행을 읽고 58.7~121ms가 걸렸다. 읽는 행은 보관 스냅샷 수에 비례한다. | 채택하지 않음 |
| `(snapshot_id, latitude, longitude)` B-tree | 엔티티 `@Index` 하나로 `ddl-auto=update`가 기존 테이블에 만든다. SQL을 바꾸지 않는다. | 위도 띠만큼 항목을 읽는다. 인덱스 7.9MB, DB 적재 단계 +11%. 넓은 반경은 테이블 스캔으로 남는다. | **채택** |
| 컬럼 순서 `(snapshot_id, longitude, latitude)` | 경도 띠가 좁은 지역에서 읽는 항목이 적다(홍천읍 20km 위도 띠 19,408행, 경도 띠 2,948행). | 시군구 중심점 259곳의 합계에서 경도 띠가 1km 25%, 5km 29%, 20km 44% 많다. 경도 띠가 더 작은 중심점은 약 40%다. [원본](../benchmarks/EXP-003/results/strip_counts_sggu.tsv) | 채택하지 않음 |
| `snapshot_id`를 뒤에 둔 순서 | 없음 | 위도 범위 안에 보관 중인 다른 스냅샷 항목도 섞여 읽는 항목이 스냅샷 수만큼 는다. `snapshot_id` 단독 조회(게시 검사 COUNT)에도 쓸 수 없다. | 채택하지 않음 |
| 공간 컬럼과 SPATIAL 인덱스 | R-tree가 위도·경도 두 축을 함께 좁힐 수 있다. | MySQL SPATIAL 인덱스는 `NOT NULL`인 공간 열 하나에만 만들 수 있고, 옵티마이저가 쓰려면 열에 SRID를 지정해야 한다. `snapshot_id`를 앞에 둘 수 없어 보관 스냅샷 전체의 점을 함께 탐색한다. POINT 열 추가·백필, 좌표 없는 8곳 처리, 공간 함수 조건으로 SQL 재작성, 엔티티 매핑이 필요하다. 미측정 | 채택하지 않음. 8만 행 규모에서 B-tree로 강남역 20km를 뺀 병원 반경 조회가 0.28~26.7ms여서 이전 비용을 정당화할 근거가 없다. [Spatial Index](https://dev.mysql.com/doc/refman/8.4/en/creating-spatial-indexes.html) |
| 거리 조건을 안쪽 WHERE의 박스 뒤로 이동 | 테이블 스캔에서 거리 계산 전에 박스로 거른다. | 인덱스 범위 접근 조합은 같거나 느렸다(홍천읍 20km 10.3 → 12.9ms). 테이블 스캔인 강남역 20km만 8ms 줄었다. | 채택하지 않음. SQL 변경 근거 없음 |
| 넓은 반경에 인덱스 강제 | 강남역 20km 129 → 101ms(진단 측정) | 비용 기반 선택을 SQL에 고정한다. 반경·지역별 기준을 정해야 하고 측정은 1곳뿐이다. | 미적용, 사용자 결정 대기 |
| 항목별 공개 병원 수의 스냅샷 사전 집계 | 반복되는 그룹 집계를 조회에서 덜 수 있다. | 게시 때 집계 일치와 실패 처리를 보장해야 한다. 임의 반경 기준값은 정확성 보존 방법을 별도 비교한다. 미측정 | 결정하지 않음 |

**선택 및 근거**는 `4c85991`에서 `Hospital`의 `@Table`에 `idx_hospital_snapshot_lat_lng (snapshot_id, latitude, longitude)`를 추가한 것이다. 쿼리 SQL은 그대로 두었다.

- `snapshot_id` 등호로 ACTIVE 스냅샷 하나만, 위도 범위로 위도 띠만 B+Tree에서 읽는다. 경도·거리 조건은 ICP로 인덱스 항목에서 걸러 원 안의 행만 클러스터 인덱스에서 읽는다.
- 범위 접근으로 바뀐 조합은 모두 빨라졌다. 1km는 강남역 75.6 → 6.39ms, 홍천읍 74.1 → 0.34ms였다.
- 위도를 앞에 둔 것은 시군구 중심점 합계에서 B+Tree가 읽는 항목이 더 적었기 때문이다.
- 조건 평가 순서는 가설대로였다. 그러나 인덱스 범위 접근에서는 순서를 바꿔도 이득이 없어 SQL을 유지했다.
- `@Index`는 기존 비급여 인덱스와 같은 방식으로 `ddl-auto=update`가 만든다. InnoDB 보조 인덱스 추가는 기본으로 테이블을 다시 만들지 않는 in-place 온라인 DDL이다. [Online DDL](https://dev.mysql.com/doc/refman/8.4/en/innodb-online-ddl-operations.html)

**트레이드오프**는 [EXP-003 인덱스 생성·크기·적재 비용](benchmark-results.md#인덱스-생성--크기--적재-비용)에 기록한 적재와 디스크 비용이다.

- **디스크** 2개 스냅샷 159,734행에서 7,880,704바이트(481페이지)다. hospital의 `index_length`는 29.1MB에서 37.0MB가 됐다.
- **생성** 기존 테이블에서 `ddl-auto=update`의 `create index`는 657.6ms였다. 같은 DDL을 다시 만든 5회는 715.9~861.0ms였다.
- **적재·정리** API를 뺀 DB 단계에서 79,867행 upsert 80문장의 실행 합 중앙값이 2,661.0 → 2,955.6ms(+11%)였다. 정리 `DELETE` 중앙값은 854.5 → 974.2ms였다. 둘 다 변경 전 반복의 범위와 겹친다. API 호출을 포함한 수집 시간 변화는 미측정이다.

**부수 효과**는 `snapshot_id`로 시작하는 기존 hospital 쿼리를 실행 계획으로 확인한 결과다.

- **게시 검사 `COUNT(*) … WHERE snapshot_id = ?`** 유니크 키 전체를 커버링 스캔하던 계획이 새 인덱스의 커버링 조회로 바뀌었다. 16만 행에서 22.5 → 7.89ms, 새 스냅샷 적재 직후 24만 행에서 31.5 → 9.25ms(1회)였다.
- **스냅샷 정리 `DELETE … WHERE snapshot_id = ?`** 지울 스냅샷이 16만 행 중 절반이거나 24만 행 중 1/3이면 계획은 변경 전과 같은 `type=ALL`이었다. 새 인덱스는 `possible_keys`에만 나왔다. 행이 없는 스냅샷은 `range`였다. 삭제하는 행마다 새 인덱스 항목도 지워야 한다.
- **상세 수집 대상 `findDetailTargets`** 테이블 스캔에서 새 인덱스 `ref`(79,867행 후 행 조회)로 바뀌었고 33.4 → 85.3ms가 됐다. 상세 수집 1회에 한 번 실행된다. 현행 유지와 `IGNORE INDEX` 힌트 중 결정을 기다린다.
- **지역 목록 `findRegions`, 미매칭 집계 `countUnmatchedYkiho`** 계획이 바뀌지 않았다.

**검증 방법과 결과**

- [HospitalLocationIndexEvolutionTest](../src/test/java/dev/chhun/hospitalcompare/hospital/entity/HospitalLocationIndexEvolutionTest.java)는 Testcontainers MySQL 8.4에 인덱스 없는 이전 hospital 테이블을 만든다. 그 뒤 `ddl-auto=update`가 인덱스를 만들고 `information_schema.statistics`의 `seq_in_index`가 `snapshot_id`, `latitude`, `longitude` 순서인지 검사한다.
- [HospitalNearbyPlanTest](../src/test/java/dev/chhun/hospitalcompare/hospital/repository/HospitalNearbyPlanTest.java)는 1km 조회를 실행한 뒤 `performance_schema`에서 전체 스캔 0회·범위 접근 1회를 확인한다. 후보 비율이 큰 5·20km는 비용 기반 선택이 데이터 분포에 따라 달라져 단정하지 않는다. 스냅샷당 50·500·5,000행, ANALYZE 유무를 새 컨테이너로 3회 돌려 1km의 선택이 같음을 확인했다.
- 성능은 [EXP-003 1차 측정](benchmark-results.md#1차-측정-병원-위치-조건-쿼리와-위치-인덱스)에서 같은 덤프·바인딩·반복으로 비교했다. 측정은 MySQL 8.4.11 컨테이너에서 했다. 로컬 개발 DB는 8.0.44로 문서·테스트 기준과 달라, 개발 DB의 실행 계획은 확인하지 않았다.

**재검토 조건**

- 강남역 20km처럼 후보가 넓은 조회는 테이블 스캔(84.8~129ms)으로 남는다. API 부하 측정에서 넓은 반경이 지연 목표를 넘으면 인덱스 강제나 최대 반경을 다시 논의한다.
- 원 안의 결과 대비 위도 띠가 큰 조회(홍천읍 20km는 88곳을 찾으려고 19,409항목)가 느린 요청으로 반복 관측되면 컬럼 순서나 공간 인덱스를 다시 비교한다.
- 병원 행 수나 보관 스냅샷 수가 늘면 인덱스 크기, 적재 비용, 스냅샷 비율에 따른 옵티마이저 선택을 다시 측정한다.
- MySQL 버전이 바뀌거나 운영 DB가 정해지면 같은 SQL로 실행 계획과 ICP 사용을 확인한다.
- 상세 수집 대상 조회의 시간이 상세 수집 시간에서 의미 있는 비중이 되면 힌트를 검토한다.
- 항목 검색의 집계와 API 부하 측정에서 특정 조인·집계가 반복적으로 많은 행을 읽으면 사전 집계를 논의한다.

**관련 코드와 테스트**는 [Hospital](../src/main/java/dev/chhun/hospitalcompare/hospital/entity/Hospital.java), [HospitalQueryRepository](../src/main/java/dev/chhun/hospitalcompare/hospital/repository/HospitalQueryRepository.java), [NonpayQueryRepository](../src/main/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayQueryRepository.java), [HospitalLocationIndexEvolutionTest](../src/test/java/dev/chhun/hospitalcompare/hospital/entity/HospitalLocationIndexEvolutionTest.java), [HospitalNearbyPlanTest](../src/test/java/dev/chhun/hospitalcompare/hospital/repository/HospitalNearbyPlanTest.java), [HospitalQueryApiTest](../src/test/java/dev/chhun/hospitalcompare/hospital/controller/HospitalQueryApiTest.java), [NonpayQueryRepositoryTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayQueryRepositoryTest.java), [NonpayPriceIndexEvolutionTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/entity/NonpayPriceIndexEvolutionTest.java)에 있다. 측정 자료는 [benchmarks/EXP-003](../benchmarks/EXP-003/README.md)에 있다.

## ADR-004 외부 API 동시 요청 상한을 수집기 고정 풀 크기로 보장

- **작성일 · 수정일** 2026-12-09 · 2026-12-09
- **상태** Accepted
- **문제와 배경** 서비스별 `HiraCallGate`의 `Semaphore`와 수집기의 고정 풀이 같은 설정값 `hira.*.max-concurrency`로 동시 요청을 각각 제한했다. 세마포어는 `909cfc8`에서 작업마다 가상 스레드를 만들던 시기에 유일한 상한으로 들어왔고, `d2e74dd`에서 풀 크기가 `max-concurrency`인 고정 풀로 바뀐 뒤에도 남았다. 문서는 세마포어를 상한 장치로 설명했지만 현재 구조에서 허가 대기가 생기는 경로는 코드에서 확인되지 않았다. 관찰된 장애는 없다. 상한을 보장하는 위치가 두 곳으로 나뉘어 설명과 실제 동작이 어긋난 것이 문제다.
- **요구사항 및 제약** 외부 API 동시 요청은 최대 4개다. 고정 스레드 풀([ADR-001](#adr-001-고정-스레드-풀을-사용한-외부-api-병렬-수집))과 서비스별 초당 호출 간격, 재시도 정책은 그대로 둔다.

### 원인과 내부 동작

커밋 `ca00775`의 코드에서 확인한 사실이다.

- 풀 크기와 허가 수가 같은 값이다. 세 수집기는 `FailFastTasks.runAll(tasks, maxConcurrency())`로 풀을 만들고, 관문도 같은 `maxConcurrency()`로 세마포어를 만들었다.
- 작업은 호출을 동기로 하나씩 보낸다. `RestClient`와 JDK HTTP Client의 블로킹 호출이고 작업은 호출 다음 저장 순서다. 상세정보의 후속 페이지도 같은 작업 안에서 순차로 부른다. 스레드 하나가 허가 둘을 동시에 쥐는 경로가 없다.
- 오케스트레이션 스레드는 병렬 단계 밖에서만 호출한다. 병원 첫 페이지와 비급여 항목 코드·통계는 응답 수신과 저장까지 마친 뒤 작업을 제출하고, 병렬 단계 동안에는 `CompletionService.take()`에서 기다린다. `runAll`은 `ExecutorService.close()`로 모든 작업이 끝난 뒤 반환하므로 비급여 1차·2차 단계도 겹치지 않는다.
- 한 프로세스는 수집기 하나만 실행하고(`CollectorRunner`), 관문은 서비스별 클라이언트마다 하나다.

따라서 동시 시도 수는 풀 스레드 수 이하이고 이는 허가 수와 같아, `Semaphore.acquire()`는 경합 없이 통과했다. 시도마다 허가를 반납해 백오프 동안 다른 작업이 자리를 쓰게 한 설계도, 풀 크기가 허가 수와 같아 반납된 자리를 쓸 스레드가 없었다. [Java 21 Semaphore](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/Semaphore.html)

세마포어는 원래부터 막지 못하던 위험도 있다. `--hira.nonpay.max-concurrency=8` 같은 설정 재정의는 풀과 허가를 함께 바꾸고, `Semaphore`는 JVM 안에서만 동작해 수집기 중복 실행을 막지 못한다. 두 위험의 노출은 이번 변경 전후가 같다.

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 사항 |
| --- | --- | --- |
| 세마포어와 풀 함께 유지 | 코드 변경이 없다. 풀 크기를 분리하는 변경이 생겨도 상한이 남는다. | 현재 구조에서 대기를 만들지 않는 장치를 상한으로 설명하게 된다. 같은 설정값을 쓰므로 설정 재정의와 중복 실행은 막지 못한다. |
| 세마포어 유지, 문서만 정정 | 변경 범위가 문서로 한정된다. | 관문 코드와 테스트가 계속 동시 상한을 다뤄 두 위치에 책임이 남는다. |
| 세마포어 제거, 상한을 수집기 단위 테스트로 고정 | 상한을 보장하는 위치가 풀 하나로 정리된다. 관문은 호출 간격과 재시도만 맡는다. | 상한이 "작업당 동기 호출 하나, 병렬 단계 밖 순차 호출"이라는 호출 규약에 의존한다. 규약이 깨지면 테스트로만 드러난다. |

**최종 선택과 근거**는 세마포어를 제거하고 상한을 수집기 고정 풀 크기로 보장하는 것이다. 수집기 하나와 서비스별 동시 4라는 현재 요구에서 세마포어는 대기를 만들지 않았고, 보장 위치를 하나로 줄이는 쪽이 유지보수와 설명에 맞다. 경합 없는 `acquire`의 비용은 무시할 수준이라 성능은 판단 근거가 아니다.

**검증 방법과 결과**는 다음과 같다. 테스트 증거이며 운영 수집의 관측은 아니다.

- [`CollectorConcurrencyTest`](../src/test/java/dev/chhun/hospitalcompare/collector/service/CollectorConcurrencyTest.java)가 세 수집기를 서비스 `max-concurrency=2`로 실행한다. WireMock 응답 변환기가 요청 처리 스레드에서 응답을 100ms 붙잡아 서버 쪽 동시 처리 수의 최댓값을 센다. 최댓값이 2와 같은지 확인해 상한을 넘지 않는 것과 병렬이 실제로 상한에 닿는 것을 함께 본다.
- 같은 테스트가 세마포어가 있는 코드(`d76c051`)와 제거한 코드(`538780a`)에서 모두 통과했다. 제거한 코드에서 병원 목록 풀 크기를 `max-concurrency + 2`로 바꾸면 기대 2, 실제 4로 실패해 테스트가 상한 위반을 잡는 것도 확인했다.
- 제거 후 `./gradlew test` 전체 358건이 통과했다(Windows 11, Docker Desktop의 Testcontainers MySQL 8.4).

**재검토 조건**은 다음 변경이 생길 때다. 이때는 관문에 동시 실행 제한을 다시 두거나 같은 효과의 장치를 함께 설계한다.

- 풀 크기를 API 동시 요청 수와 다르게 둘 때. DB 저장 동안 비는 API 자리를 채우려고 풀을 키우거나, ADR-001의 API·DB 단계 분리를 도입하는 경우다.
- 작업 안에서 호출을 병렬로 보내거나, 병렬 단계 중에 오케스트레이션 스레드가 호출할 때
- 한 프로세스에서 여러 수집기를 동시에 실행할 때

설정 재정의와 수집기 중복 실행에서 상한을 강제하는 방법은 이 결정과 별개로 논의한다.

**관련 코드와 테스트**는 [HiraCallGate](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraCallGate.java), [FailFastTasks](../src/main/java/dev/chhun/hospitalcompare/collector/service/FailFastTasks.java), [CollectorConcurrencyTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/CollectorConcurrencyTest.java), [HiraCallGateTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraCallGateTest.java)에 있다.
