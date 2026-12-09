# HIRA Nonpay

![서울 강남구 반경 1km 안 병원을 거리순 목록과 지도 마커로 보여주는 화면](docs/프로젝트%20소개.png)

## 프로젝트 소개

건강보험심사평가원(HIRA) Open API를 바탕으로 주변 병원을 찾고 비급여 진료비를 비교하는 서비스입니다. 전국 병원 목록 약 8만 건을 다루며, 지도에서 병원별 가격과 진료시간을 함께 확인할 수 있습니다.

## 아키텍처

![HIRA Nonpay 아키텍처. HIRA Open API에서 수집기를 거쳐 MySQL에 적재하고 조회 서버가 ACTIVE 데이터를 브라우저에 제공하는 흐름](docs/architecture.png)

## ERD

![HIRA Nonpay ERD](docs/erd.png)

## 기술 스택

| 구분 | 기술 | 프로젝트에서의 역할 |
| --- | --- | --- |
| 백엔드 | Java 21, Spring Boot 4.1.1, Spring MVC | 단발 수집기와 조회 API |
| 데이터베이스 | MySQL, Spring Data JPA, Spring JDBC | 스냅샷 상태 관리, JDBC Batch 적재, SQL 조회 |
| 외부 연동 | HIRA Open API, Spring RestClient, Jackson XML | 병원 목록·비급여·상세정보 수집 |
| 화면 | Thymeleaf, JavaScript, Kakao Maps JavaScript SDK | 지도, 병원 탐색, 비급여 가격 비교 |
| API 문서 | springdoc-openapi, Swagger UI | 조회 API 명세와 호출 확인 |
| 빌드·테스트 | Gradle Wrapper, JUnit, WireMock, Testcontainers(MySQL 8.4) | 빌드, 외부 응답 재현, MySQL 통합 테스트 |

## 주요 기술적 선택 이유

### 1. 외부 API 병렬 수집과 실패 전파

전국 병원 목록을 순차 호출하면 페이지마다 네트워크 응답을 기다리게 됩니다. 수집 작업을 페이지 단위로 나누고, 동시 실행 수와 호출 간격을 각각 제어했습니다.

- **호출량 제어** — 서비스별 동시 요청 수(4)만큼의 고정 스레드 풀에서 작업마다 호출을 하나씩 보내 동시 요청을 최대 4개로 제한합니다. 서비스별 호출 관문의 `RateLimiter`는 병원 목록·비급여 초당 5회, 상세정보 초당 10회에 해당하는 간격으로 호출을 예약합니다. 재시도도 같은 관문을 다시 통과합니다. 관문의 `Semaphore`는 풀과 같은 상한을 중복으로 걸고 있어 제거했습니다. [ADR-004](docs/technical-decisions.md#adr-004-외부-api-동시-요청-상한을-수집기-고정-풀-크기로-보장)
- **스레드별 책임과 공유 상태** — 메인 스레드는 작업 제출과 게시 판단을 맡고, 워커는 요청·검증·적재를 수행합니다. 여러 워커가 갱신하는 건수는 `AtomicInteger`, 항목별 수집 정보는 `ConcurrentHashMap`으로 관리합니다. 정상 경로에서는 메인 스레드가 모든 `Future.get()`을 마친 뒤 최종 집계를 확인합니다. [Java Future의 메모리 가시성](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/Future.html)
- **실패 감지와 종료** — 제출 순서대로 결과를 기다리면 느린 페이지가 다른 작업의 실패 확인을 늦출 수 있어 `ExecutorCompletionService`로 완료된 작업부터 확인합니다. 실패 시 남은 작업에 취소를 요청하고, 워커가 실제로 종료된 뒤 실패 상태를 기록합니다. [지연 응답과 일일 한도 오류 재현 테스트](src/test/java/dev/chhun/hospitalcompare/collector/service/HospitalCollectorCancellationTest.java)

![서비스별 호출 관문과 완료 순서 기반 실패 처리](docs/api-collection.png)

전국 병원 **79,867건**을 수집한 과거 탐색에서 동시 실행 4개 조건으로 페이지 크기 100건과 1,000건을 비교했습니다. 호출 수는 **803회 → 80회**, 수집 시간은 **28.8분 → 2.2분**으로 기록됐고, 1,000건을 기본값으로 채택했습니다. [전국 수집 기록](docs/benchmark-results.md#exp-000-전국-병원-목록-수집-탐색-기록)

### 2. 부분 적재를 격리하는 스냅샷 게시

공개 데이터에 직접 Upsert하면 수집이 중단됐을 때 이미 갱신된 페이지와 기존 페이지가 함께 조회될 수 있습니다. 새 데이터는 `STAGE`에 모으고 조회 API는 출처별 `ACTIVE`를 읽도록 구성했습니다.

- **적재 트랜잭션** — Spring의 명령형 트랜잭션은 호출 스레드에 바인딩됩니다. 워커가 HTTP 응답을 받아 검증을 마친 뒤 저장 리포지토리의 `@Transactional` 메서드를 호출합니다. 데이터 적재와 품질 이슈 저장은 별도 커밋이므로 중간에 실패한 실행의 행이 일부 남을 수 있으며, 해당 행은 새 스냅샷에 속합니다. [Spring 트랜잭션의 스레드 경계](https://docs.spring.io/spring-framework/docs/7.0.9/javadoc-api/org/springframework/transaction/annotation/Transactional.html)
- **품질 확인** — 병원 목록은 적재 건수가 0건이거나, 이전 `ACTIVE` 건수의 80% 미만이거나, 필수값 누락률이 5%를 넘으면 게시를 막습니다. 비급여 가격은 `(snapshot_id, npay_cd, ykiho)` 유니크 키와 Upsert를 사용해 같은 스냅샷에 동일 업무 키가 들어와도 행이 중복되지 않게 합니다. [병원 목록 게시 검사](src/main/java/dev/chhun/hospitalcompare/collector/service/SnapshotGate.java)
- **공개 상태 전환** — 메인 스레드는 검증을 통과한 뒤 같은 출처의 기존 `ACTIVE`를 `RETIRED`로, 새 `STAGE`를 `ACTIVE`로 한 트랜잭션에서 바꿉니다. 실패하면 기존 `ACTIVE`를 유지하며, 정리 시에도 가장 최근 `RETIRED`의 데이터 행을 보관합니다. [스냅샷 상태 전환 테스트](src/test/java/dev/chhun/hospitalcompare/snapshot/service/SnapshotServiceTest.java)

![수집 중에는 기존 ACTIVE를 조회하고 신규 STAGE는 품질 검증을 통과한 뒤 한 트랜잭션에서 공개하는 흐름](docs/snapshot-publication.png)

### 3. 적재와 조회 패턴에 맞춘 DB 접근

#### JDBC Batch Upsert

Spring Data JPA의 `saveAll()`은 엔티티별로 `save()`를 호출합니다. 이 프로젝트의 엔티티에 사용하는 `IDENTITY` 키에서는 Hibernate가 엔티티 INSERT를 JDBC 배치로 묶는 데 제약이 있습니다. 수집 리포지토리는 `JdbcTemplate.batchUpdate()`로 한 페이지의 행을 바인딩하고, MySQL의 `ON DUPLICATE KEY UPDATE`로 키 충돌을 처리합니다. Connector/J의 `rewriteBatchedStatements=true`는 재작성 가능한 배치를 다중 행 INSERT로 묶습니다. [Spring Data JPA 구현](https://github.com/spring-projects/spring-data-jpa/blob/main/spring-data-jpa/src/main/java/org/springframework/data/jpa/repository/support/SimpleJpaRepository.java) · [Hibernate 배치 동작](https://docs.hibernate.org/orm/7.4/userguide/html_single/#batch) · [Connector/J SQL 재작성](https://dev.mysql.com/doc/connector-j/en/connector-j-connp-props-performance-extensions.html)

![개별 INSERT와 Connector/J의 다중 행 INSERT 재작성 비교](docs/jdbc-batch-insert.png)

#### 반경 검색과 병원별 가격 조회

- **반경 검색** — 위도·경도 `BETWEEN` 조건으로 Bounding Box 안의 후보를 좁히고, MySQL `ST_Distance_Sphere`로 원의 실제 반경에 포함되는지 판정합니다. [병원 반경 조회 SQL](src/main/java/dev/chhun/hospitalcompare/hospital/repository/HospitalQueryRepository.java)
- **위치 인덱스** — 인덱스가 없을 때 반경 조회는 반경과 관계없이 두 스냅샷의 159,734행을 모두 읽었습니다. `(snapshot_id, latitude, longitude)` 복합 인덱스를 추가해 ACTIVE 스냅샷의 위도 범위만 B+Tree에서 읽고, 경도와 거리 조건은 인덱스 항목 단계(ICP)에서 거르도록 했습니다. 같은 데이터에서 1km 조회는 강남역 75.6 → 6.39ms, 홍천읍 74.1 → 0.34ms가 됐습니다. 후보가 넓은 강남역 20km는 옵티마이저가 테이블 스캔을 유지합니다. [측정 조건과 결과](docs/benchmark-results.md#1차-측정-병원-위치-조건-쿼리와-위치-인덱스) · [선택 근거와 대안](docs/technical-decisions.md#adr-003-위치-검색과-집계의-성능-개선-조건) · [기존 스키마 변경 테스트](src/test/java/dev/chhun/hospitalcompare/hospital/entity/HospitalLocationIndexEvolutionTest.java)
- **병원별 가격 조회** — 기존 유니크 키 `(snapshot_id, npay_cd, ykiho)`의 가운데 열인 `npay_cd`는 병원 상세의 조회 조건에 없습니다. `snapshot_id`와 `ykiho`가 인덱스의 선두에서 이어지도록 별도 복합 인덱스를 추가했습니다. Testcontainers에서 이전 가격 테이블을 재현한 뒤 인덱스가 생성되고 컬럼 순서가 맞는지 검사합니다. [MySQL 복합 인덱스](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html) · [기존 스키마 변경 테스트](src/test/java/dev/chhun/hospitalcompare/nonpay/entity/NonpayPriceIndexEvolutionTest.java)

![Bounding Box와 실제 반경의 관계, 병원별 비급여 조회 조건에 대응하는 복합 인덱스](docs/hospital-query.png)

[상세 설계와 트레이드오프](docs/technical-decisions.md) · [적재 성능 검증 계획과 조회 실행 계획 측정](docs/benchmark-results.md)
