# 기술적 의사결정 기록 (ADR)

상태는 `Proposed`(검토 중), `Accepted`(채택), `Rejected`(기각), `Superseded`(후속 ADR로 대체)를 사용한다. 기존 ADR을 대체할 때는 번호, 변경일, 결정이 바뀐 이유와 후속 ADR 링크를 남긴다. 최초 작성일은 문서화 날짜이며 실제 변경 이력은 커밋으로 추적한다. 아래 검증 항목에서 테스트의 존재와 성능 측정은 각각 근거를 표시한다.

## ADR-001 고정 스레드 풀을 사용한 외부 API 병렬 수집

- **작성일 · 수정일** 2026-12-06 · 2026-12-06
- **상태** Accepted
- **문제와 배경** 약 8만 건의 병원 목록을 여러 페이지로 수집해야 한다. 2026-10-03 실측 이력에는 페이지 크기에 따른 호출 횟수 차이와 짧은 읽기 제한에서 재시도가 잦았던 상황이 기록돼 있다. [과거 수집 기록](benchmark-results.md#exp-000-전국-병원-목록-수집-탐색-기록)
- **요구사항 및 제약** 외부 API 동시 요청은 최대 4개다. 서비스별 초당 호출 간격도 지키고, 재시도 후에도 한 작업이 실패하면 남은 작업을 중단해 이전 ACTIVE를 유지한다. 고정 스레드 풀이 확정된 프로젝트 조건이다.

### 원인과 내부 동작

- 외부 API 호출, 재시도 대기, 검증, DB 저장을 워커 한 개가 순서대로 수행한다. 오케스트레이션 스레드는 페이지·기관 작업을 만들고 완료 순서로 `Future.get()`을 호출해 뒤에 제출된 작업의 실패도 감지한다. 실패 시 보관한 Future를 취소하고 풀 종료까지 기다린다. 인터럽트 응답성에 따라 실제 종료 시간이 달라질 수 있다. [Java 21 CompletionService](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/CompletionService.html)
- `Semaphore`는 동시 시도 수, `RateLimiter`는 시도 사이의 예약 간격을 제어한다. 풀 크기는 DB 저장과 백오프를 포함한 작업 전체에 적용된다. 워커가 DB를 저장하는 동안 API 관문에는 빈 자리가 생길 수 있다.
- Java Memory Model의 Happens-Before 관계에서 작업 제출 전 쓰기는 워커 시작 후에, 완료한 워커의 쓰기는 대응하는 `Future.get()` 이후에 보인다. 이 가시성 관계와 별개로 여러 워커가 동시에 쓰는 카운터에는 원자적 갱신이 필요하다. 코드에서 `AtomicInteger`는 행 수와 같이 원자적 증가가 필요한 값, `LongAdder`는 호출·시간 합계에 쓰인다. 진행 중 읽는 `LongAdder.sum()`은 동시 갱신 전체를 포함하는 원자적 스냅샷으로 사용할 수 없다. `ConcurrentHashMap`과 키 집합은 항목별 수신 수·가격 존재 여부·진료과목 수신 기관에 사용하며, 여러 자료구조에 걸친 갱신은 개별 연산이다. 오케스트레이션에서만 사용하는 `HashSet`과 작업 내부의 파싱 결과는 각 실행 스레드에 한정된다. [Java 21 ExecutorService](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ExecutorService.html) · [LongAdder](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/atomic/LongAdder.html)
- `Executors.newFixedThreadPool`은 공유 무제한 작업 큐를 쓴다. 구현은 작업 목록, 제출용 큐, Future를 함께 보관한다. 작업 수가 커지면 대기 작업과 객체가 늘 수 있다. Bounded Queue를 쓰는 방안에는 용량에 도달했을 때 생산자가 대기하거나 제출량을 제한하는 Backpressure 정책이 함께 필요하다. [Java 21 Executors](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/Executors.html)

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 사항 |
| --- | --- | --- |
| 현재 고정 풀과 완료 순서 처리 유지 | 제한된 워커 수, 단계별 실패 감지, 현재 동작과 호환 | 백오프와 DB 적재에 워커를 점유하고 대기 큐가 증가할 수 있다. |
| 고정 풀에서 완료 건만큼 다음 작업 제출 또는 Bounded Queue와 Backpressure 적용 | 대기 작업과 Future 보유량을 제한할 수 있다. | 단계별 선행 작업, 제출 차단·거절, 인터럽트, 첫 실패 이후 제출 중단을 함께 검증해야 한다. |
| 작업별 결과를 돌려주고 오케스트레이션에서 집계하는 Thread Confinement | 공유 카운터와 맵을 줄이고 집계 책임을 명확히 할 수 있다. | 부분 실패 시 지표 처리와 진행 로그 방식이 달라지며 결과 객체 보유량이 늘 수 있다. |
| API와 DB 저장 실행 단계 분리 | API 대기와 DB 점유를 독립적으로 관찰·제어할 수 있다. | 전송 버퍼, Backpressure, 실패 전파 및 DB 커넥션 상한 관리가 필요하다. |

**최종 선택과 근거**는 프로젝트 제약과 커밋 `d2e74dd`에 따라 고정 플랫폼 스레드 풀을 유지하는 것이다. 설정상 풀 크기와 관문 동시 수는 4이며, 동일 워커 안에서 HTTP를 마친 다음 저장 트랜잭션을 시작한다. 기존 변경 이력은 제한된 동시성에서 단순한 풀과 소수의 재시도에서 발생하는 워커 대기를 감수한 근거를 남겼다. 집계 구조와 제출 방식의 성능 비교 자료는 확인되지 않았다. [트랜잭션 경계](architecture.md#트랜잭션과-jdbc-batch)

**검증 방법과 결과**는 `FailFastTasksTest`의 풀 상한, `HiraCallGateTest`의 동시 호출 상한과 재시도, `HospitalCollectorCancellationTest`의 강제 실패와 요청 취소 시나리오를 기준으로 한다. 워커 종료 지연과 큐·Heap의 현재 측정은 [EXP-001](benchmark-results.md#exp-001-고정-풀-수집의-기준선과-실패-종료)에서 진행할 계획이다.

**재검토 조건**은 최대 대기 작업 또는 Heap·GC의 증가, 실패 감지와 종료 사이의 긴 지연, API·DB 단계의 병목이 반복 관측되는 경우다. 비교 중에도 동시 요청 상한을 유지한다.

**관련 코드와 테스트**는 [FailFastTasks](../src/main/java/dev/chhun/hospitalcompare/collector/service/FailFastTasks.java), [HiraCallGate](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraCallGate.java), [FailFastTasksTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/FailFastTasksTest.java), [HiraCallGateTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraCallGateTest.java), [HospitalCollectorCancellationTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/HospitalCollectorCancellationTest.java)에 있다.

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

- **작성일 · 수정일** 2026-12-06 · 2026-12-06
- **상태** Proposed
- **문제와 배경** 반경 검색은 후보 범위와 좌표 분포에 따라 조인·거리 계산·정렬 비용이 달라질 수 있다. 항목 검색의 공개 기관 수와 가격 비교의 전체 반경 기준값에도 계산 비용이 있다. 대표 데이터에서 어떤 비용이 병목인지 보여주는 실행 계획과 부하 결과가 필요하다.
- **요구사항 및 제약** 반경 밖 제외, 정렬 순서, ACTIVE 범위, `openNow` 필터 전 기준값 의미를 유지한다. 저장·삭제 비용과 데이터 정합성도 함께 비교한다.

### 원인과 내부 동작

`BoundingBox`는 위·경도 범위로 후보를 정하고 `ST_Distance_Sphere`는 원 안의 구면 거리를 판정한다. 병원 기본 조회의 유니크 키는 `(ykiho, snapshot_id)` 순서다. `snapshot_id`만 사용하는 조회에 이 키의 왼쪽 접두사가 맞지 않으므로 실제 접근 경로는 실행 계획에서 확인한다. 비급여 가격의 `(snapshot_id, npay_cd, ykiho)`는 항목 단위 조회에, `idx_nonpay_price_snapshot_ykiho`는 병원별 가격의 조회 조건에 대응한다. 인덱스 선택, 처리 행 수와 개선 폭은 DB의 분포와 쿼리별로 확인해야 한다. [MySQL 복합 인덱스](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html)

항목 검색은 SQL에서 공개 병원 수를 집계한다. 반경 기준값은 요청별 반경 후보 전체를 사용해 애플리케이션에서 계산한다. 전국·시도·종별 기준값은 HIRA가 제공한 집계를 스냅샷에 적재해 조회한다. 고정된 항목별 공개 수는 사전 집계 후보지만, 가변 중심·반경은 사전 집계에서 동일한 의미를 유지할 수 있는지 따로 검토해야 한다. [조회 구조](architecture.md#db-조회)

### 대안과 트레이드오프

| 방안 | 장점 | 비용과 확인 사항 |
| --- | --- | --- |
| 현재 Bounding Box 및 거리 SQL 유지 | 스키마 변경 없이 현재 결과의 기준선을 얻을 수 있다. | 반경이 크거나 밀집 지역이면 거리 계산과 후보 정렬 비용이 늘 수 있다. |
| 위치용 B-tree 복합 인덱스 비교 | `(snapshot_id, latitude, longitude)`와 같은 후보의 범위 접근을 실험할 수 있다. | 두 범위 열과 종별 조건의 실제 필터링 방식, 인덱스 공간·쓰기 비용을 확인한다. |
| 공간 컬럼과 Spatial Index 후보 실험 | 공간 조건에서 접근 경로를 줄일 가능성이 있다. | SRID 제약, 좌표 변환, 공간 조건 재작성, 기존 데이터 이전이 필요하다. [MySQL Spatial Index](https://dev.mysql.com/doc/refman/8.4/en/spatial-index-optimization.html) |
| 항목별 공개 병원 수의 스냅샷 사전 집계 | 반복되는 그룹 집계를 조회에서 덜 수 있다. | 게시 때 집계 일치와 실패 처리를 보장해야 한다. 임의 반경 기준값은 정확성 보존 방법을 별도 비교한다. |

**선택 및 근거**는 `7042cfa`와 `3d8dba3`으로 확인한 현재 SQL을 비교 기준으로 두고 개선안의 채택을 보류하는 것이다. `cf020ed`로 병원별 비급여 인덱스의 추가를 확인했다. 실제 적용 여부는 요청별 실행 계획에서 확인한다.

**검증 방법과 결과**는 조회 동작과 인덱스 생성 검증에 기존 테스트를 사용한다. 대표 지역·반경·항목 조합의 `EXPLAIN ANALYZE`에서 실제 행 수, 반복 횟수, 조인 순서와 시간을 수집하는 [EXP-003](benchmark-results.md#exp-003-반경-조회와-집계-실행-계획)은 미측정이다.

**재검토 조건**은 운영 데이터 규모의 반복 측정에서 검색 지연이 합의한 목표를 넘거나, 특정 조인·거리 계산·집계가 반복적으로 많은 행을 읽는 경우다.

**관련 코드와 테스트**는 [HospitalQueryRepository](../src/main/java/dev/chhun/hospitalcompare/hospital/repository/HospitalQueryRepository.java), [NonpayQueryRepository](../src/main/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayQueryRepository.java), [HospitalQueryApiTest](../src/test/java/dev/chhun/hospitalcompare/hospital/controller/HospitalQueryApiTest.java), [NonpayQueryRepositoryTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayQueryRepositoryTest.java), [NonpayPriceIndexEvolutionTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/entity/NonpayPriceIndexEvolutionTest.java)에 있다.
