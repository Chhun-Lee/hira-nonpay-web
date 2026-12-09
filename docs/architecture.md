# 시스템 아키텍처

기준 소스는 `f9a7c4c`다. 기술 선택 근거는 [ADR](technical-decisions.md), 실험 이력은 [벤치마크](benchmark-results.md), 실행 프로파일과 수집 인수는 [실행 모드](#실행-모드와-패키지)와 [수집 파이프라인](#수집-파이프라인)을 참조한다.

## 현재 구조 (As-Is)

### 실행 모드와 패키지

```mermaid
flowchart LR
    HIRA["HIRA Open API"] -->|"XML 응답"| Collector["collector · 단발 수집"]
    Collector -->|"검증 후 STAGE 적재"| DB[("MySQL")]
    Collector -->|"출처별 ACTIVE 전환"| DB
    API["api · 조회 서버"] -->|"ACTIVE 데이터 조회"| DB
    Browser["브라우저"] -->|"검색·비교·상세 요청"| API
    API -->|"Thymeleaf 화면 및 JSON"| Browser
    Browser -->|"지도 표시"| Kakao["Kakao Maps SDK"]
```

패키지 접두사는 `dev.chhun.hospitalcompare`다.

| 패키지 | 책임 |
| --- | --- |
| [`collector`](../src/main/java/dev/chhun/hospitalcompare/collector/) | 실행 인수 분기, 수집 순서, 페이지 작업 실행, 정규화·검증, 게시 기준 |
| [`hira`](../src/main/java/dev/chhun/hospitalcompare/hira/) | 서비스별 클라이언트, HTTP·XML 처리, 호출량 제어, 재시도 |
| [`snapshot`](../src/main/java/dev/chhun/hospitalcompare/snapshot/) | 버전 상태, 출처별 전환과 정리, 품질 이슈 기록 |
| [`hospital`](../src/main/java/dev/chhun/hospitalcompare/hospital/) | 병원 기본 데이터 적재, 위치·종별·지역 조회, 페이지 진입점 |
| [`nonpay`](../src/main/java/dev/chhun/hospitalcompare/nonpay/) | 비급여 항목·가격·통계 적재, 항목 검색과 가격 비교 |
| [`detail`](../src/main/java/dev/chhun/hospitalcompare/detail/) | 세부정보·진료과목 적재와 조회, 현재 진료 상태 판정 |
| [`global`](../src/main/java/dev/chhun/hospitalcompare/global/) | 공통 웹 설정, `BoundingBox`, `RateLimiter` |
| [`resources`](../src/main/resources/) | 프로파일 설정, Thymeleaf 페이지, 지도·목록·비교·상세 화면용 JS/CSS |

### 수집 파이프라인

[`CollectorRunner`](../src/main/java/dev/chhun/hospitalcompare/collector/runner/CollectorRunner.java)는 `collector` 프로파일에서 한 번에 하나의 수집 대상을 실행한다. 각 수집기는 새 `STAGE`를 만든 뒤 행 검증, 적재, 게시 검사를 수행한다.

| 대상 | 수집 순서 | 게시 검사와 시험 실행 |
| --- | --- | --- |
| `hospital` | `HiraClient`로 첫 페이지를 받아 `totalCount`와 페이지 크기를 정하고 적재한다. 2페이지부터 병렬로 가져온다. | 적재 건수가 0이거나, 필수값 누락 비율이 5%를 넘거나, 이전 ACTIVE 대비 80% 미만이면 실패한다. `--sgguCd`에도 일반 게시 규칙이 적용된다. 일부 지역은 격리된 개발 DB에서 실행한다. |
| `nonpay` | `NonpayClient`로 항목 코드, 종별·시도 통계를 순차 수집한다. 종별 통계에 나온 항목을 대상으로 첫 페이지 전체를 병렬 수집한 뒤 나머지 페이지를 병렬 수집한다. | 가격 0건, 제외 행 5% 초과, 이전 가격 건수의 80% 미만, 가격이 없는 대상 항목 5% 초과를 검사한다. `--items`는 이전 건수 비교를 건너뛰며 수집 예외 없이 끝난 실행은 게시 검사 사유를 함께 기록할 수 있는 `TRIAL`로 남는다. |
| `detail` | 병원 목록 ACTIVE에서 병원급 종별을 고른다. `DetailClient`로 기관마다 세부정보와 진료과목을 별도 작업으로 보내고, 각 작업에서 후속 페이지를 순차 조회한다. | 대상 0건, 진료과목 없는 기관 5% 초과, 이전 세부정보 건수의 80% 미만, 해석 불가 진료시각 5% 초과를 검사한다. `--sgguCd`는 비급여 시험 실행과 같은 상태 규칙을 따른다. |

병원 목록과 비급여는 첫 페이지가 요청 크기보다 작고 전체 건수가 더 많을 때 실제 첫 페이지 건수를 이후 요청 크기로 사용한다. 병원 목록·비급여에서 응답상의 전체 건수와 실제 수신 건수 차이는 경고로 기록되며, 게시 여부에는 표의 기준이 적용된다. [수집기와 게이트](../src/main/java/dev/chhun/hospitalcompare/collector/service/)

### 오케스트레이션 스레드와 워커

- Runner가 실행되는 오케스트레이션 스레드는 수집 범위와 단계별 작업을 정하고, 병원 첫 페이지나 비급여 코드·통계처럼 순차 처리할 작업을 실행한다. 병렬 단계가 반환하면 건수를 대조하고 게시 상태를 결정한 뒤 정리와 최종 로그를 처리한다.
- [`FailFastTasks.runAll`](../src/main/java/dev/chhun/hospitalcompare/collector/service/FailFastTasks.java)은 병렬 단계마다 서비스의 `maxConcurrency` 크기로 고정 플랫폼 스레드 풀을 만든다. 이 풀 크기가 서비스별 API 동시 요청 상한이다. 작업 하나는 API를 동기로 하나씩 호출하고, 오케스트레이션 스레드는 병렬 단계 밖에서만 호출한다. 워커는 할당된 API 호출, 행 검증, DB 적재와 집계를 수행한다. API 호출과 DB 적재, 대기와 재시도 모두 해당 워커의 작업 시간에 포함된다.
- 오케스트레이션 스레드는 `ExecutorCompletionService`로 먼저 끝난 작업부터 결과를 확인한다. 실패나 인터럽트가 발생하면 `Future.cancel(true)`를 호출하고 풀의 종료를 기다린 뒤 수집 결과를 처리한다. 중단 요청에 즉시 반응하지 않는 I/O가 있으면 종료가 늦어질 수 있다. [Java 21 ExecutorService](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ExecutorService.html)

### 외부 API 호출 제한과 재시도

세 클라이언트는 각 서비스용 [`HiraApiCaller`](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraApiCaller.java)를 사용한다. 호출부는 `RestClient`에서 JDK HTTP Client로 요청을 보내고 Jackson XML로 응답을 읽는다. 서비스 키를 URI 변수로 인코딩하며 네트워크 예외와 리다이렉트 주소를 기록할 때 URL의 키를 가린다.

| 서비스 설정 | 기본 동시 요청 | 초당 호출 설정 | 읽기 제한 |
| --- | ---: | ---: | ---: |
| `hira.hosp-info` | 4 | 5 | 30초 |
| `hira.nonpay` | 4 | 5 | 120초 |
| `hira.detail` | 4 | 10 | 10초 |

[`HiraCallGate`](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraCallGate.java)는 각 시도에서 [`RateLimiter`](../src/main/java/dev/chhun/hospitalcompare/global/util/RateLimiter.java)의 다음 허가 시각을 기다린 뒤 호출·파싱한다. `RateLimiter`는 `1/rate` 간격으로 슬롯을 예약하고 잠금 밖에서 대기한다. 워커는 재시도 백오프 동안 유지되며 각 재시도는 관문에 다시 진입한다. 동시 요청 수는 관문이 아니라 위의 고정 풀 크기가 제한한다. 이 한도는 단일 프로세스에서 수집기 하나가 실행될 때 적용되며 프로젝트 운영 상한은 동시 4개다. [ADR-004](technical-decisions.md#adr-004-외부-api-동시-요청-상한을-수집기-고정-풀-크기로-보장) · [설정](../src/main/resources/application-collector.yml)

연결 제한 기본값은 3초다. 연결·읽기 I/O 실패, 일반 HTTP 5xx, 게이트웨이 `04`·`05`·`23`은 최초 호출 이후 최대 3회 더 시도하며 기본 백오프는 500ms부터 증가해 최대 5초, 지터가 적용된다. 게이트웨이 오류는 HTTP 200이어도 XML 루트에서 식별한다. 일 한도(`22`), 미등록 키(`30`), API 결과 코드 오류(`resultCode != 00`) 등은 즉시 예외로 반환한다. [오류 처리 이력과 테스트](troubleshooting.md)

### 트랜잭션과 JDBC Batch

| 구간 | 트랜잭션 경계 |
| --- | --- |
| HTTP 및 검증 | `collect`와 워커에 수집 전체를 감싸는 트랜잭션이 없다. 호출과 재시도를 마친 뒤 해당 페이지나 기관 데이터를 저장한다. |
| 적재 | 데이터 upsert와 품질 이슈 INSERT는 각각의 Repository 메서드에 `@Transactional`이 적용된다. 두 호출 사이에 실패하면 해당 스냅샷에 일부 커밋이 남을 수 있다. |
| 상태 | `startStage`, `activate`, `fail`, `endTrial`은 각각 서비스 메서드의 트랜잭션에서 실행한다. |
| 조회와 정리 | 주요 조회 서비스는 읽기 전용 트랜잭션에서 ACTIVE를 선택하고 데이터를 읽는다. 가격 정리는 기본 10,000행씩 문장 단위로 커밋하며, 병원·상세 정리기는 각자의 `deleteRows` 트랜잭션으로 삭제한다. |

수집 데이터는 `JdbcTemplate.batchUpdate`와 MySQL `INSERT … ON DUPLICATE KEY UPDATE`로 적재한다. 병원 목록과 비급여는 API 페이지에 담긴 유효 행을, 상세는 기관별 세부정보 또는 모아 둔 진료과목을 넘긴다. 적재 배치의 행 수는 전달된 목록 길이에 따른다. 페이지 기본값은 병원·비급여 1,000건, 상세 100건이다. `rewriteBatchedStatements=true`가 설정돼 있다. 10,000행은 비급여 가격 **삭제** 크기다. 테이블별 키와 멱등성의 범위는 [적재 ADR](technical-decisions.md#adr-002-jdbc-batch-upsert와-스냅샷-게시)을 참조한다.

### 스냅샷 생명주기

1. [`SnapshotService.startStage`](../src/main/java/dev/chhun/hospitalcompare/snapshot/service/SnapshotService.java)는 같은 출처에 남은 `STAGE`를 중단된 수집으로 표시하여 `FAILED`로 바꾸고, 한국 시간 기준일로 새 `STAGE`를 만든다.
2. 수집 행은 `snapshot_id`로 버전에 귀속된다. 출처는 `HOSPITAL_LIST`, `NONPAY`, `HOSPITAL_DETAIL`이다.
3. 게시 검사에 성공하면 같은 출처의 기존 `ACTIVE`를 `RETIRED`로 바꾸고 새 `STAGE`를 `ACTIVE`로 바꾼다. 두 상태 변경은 `activate`의 한 DB 트랜잭션에서 커밋된다. 실패하면 이전 `ACTIVE`를 계속 조회한다.
4. 수집 후 같은 출처의 최신 `RETIRED`와 `ACTIVE` 데이터 행은 보관한다. 나머지 `RETIRED`·`FAILED`·`TRIAL` 데이터 행은 정리 대상이다. 스냅샷 메타데이터와 품질 이슈는 보존한다.
5. 비급여·상세 수집기는 게시 결정 후 정리나 정보성 집계 오류를 로깅하고 상태를 유지한다. 병원 목록은 게시 이후 정리·이슈 집계의 예외가 Runner까지 전파될 수 있다.

### DB 조회

- 병원 반경 검색은 ACTIVE 병원 목록과 선택적 종별 조건으로 조회한다. [`HospitalQueryRepository`](../src/main/java/dev/chhun/hospitalcompare/hospital/repository/HospitalQueryRepository.java)는 위·경도 `BoundingBox`로 후보를 줄이고 `ST_Distance_Sphere(POINT(경도, 위도), ...)`로 원 안의 결과를 거리·기관 키 순으로 정렬한다. 검색 반경 입력은 1~20,000m다. 기본 검색은 SQL에서 500곳으로 제한하고, `openNow=true`는 병원급 후보를 판정한 뒤 500곳으로 자른다. hospital의 `idx_hospital_snapshot_lat_lng (snapshot_id, latitude, longitude)`는 ACTIVE 스냅샷의 위도 범위까지 B+Tree 탐색을 좁히고, 경도와 거리 조건은 인덱스 항목에서 ICP로 거른다. 후보가 스냅샷의 큰 비율을 차지하는 넓은 반경은 옵티마이저가 테이블 스캔을 고를 수 있다. [ADR-003](technical-decisions.md#adr-003-위치-검색과-집계의-성능-개선-조건)
- [`NonpayQueryRepository`](../src/main/java/dev/chhun/hospitalcompare/nonpay/repository/NonpayQueryRepository.java)는 비급여 ACTIVE의 해당 항목 가격을 병원 목록 ACTIVE의 기관과 `ykiho`로 조인하고 같은 반경 조건을 사용한다. `NonpayQueryService`는 반경 전체로 통계를 계산하고 조회 목록을 가격순 또는 거리순으로 최대 500곳까지 반환한다. `openNow` 필터를 켜도 반경 기준값은 필터 전 전체에서 계산한다. 전국·시도·종별 기준값은 HIRA 통계 스냅샷에서 읽는다. 항목 검색의 공개 병원 수는 SQL에서 집계한다.
- [`HospitalDetailService`](../src/main/java/dev/chhun/hospitalcompare/detail/service/HospitalDetailService.java)는 한 읽기 트랜잭션에서 세 출처의 ACTIVE를 조회해 기본 정보, 상세, 비급여를 조합한다. [`DetailQueryRepository.findDetails`](../src/main/java/dev/chhun/hospitalcompare/detail/repository/DetailQueryRepository.java)는 다건 진료 상태 판정에 필요한 기관을 중복 제거한 뒤 `IN` 목록을 1,000개씩 나눠 읽는다. `OpenStatusService`는 한국 시각과 설정에 등록된 공휴일, 저장된 진료시간을 사용하며 정보가 없으면 `UNKNOWN`으로 판정한다.

### 전제와 한계

- 수집기 한 번에 하나를 전제로 한다. 애플리케이션 간 공용 호출 관문과 출처별 ACTIVE 단일성을 강제하는 DB 제약은 현 코드에서 확인되지 않았다. 출처별 독립 게시로 인해 기준일이 다를 수 있다.
- 새 수집은 새 스냅샷에서 전체 흐름을 시작한다. API 원본이 페이지 요청 사이에 바뀌면 건수가 어긋날 수 있고, 비율 기반 검사는 개별 행의 완전성을 증명하지 않는다.
- `FailFastTasks`는 한 단계의 작업을 한꺼번에 만들고 무제한 큐에 제출한다. 대기 작업 수를 제한하는 제출 정책은 아직 검토 사항이다.
- API 동시 요청 상한은 호출 규약에 의존한다. 작업당 동기 호출 하나, 병렬 단계 밖에서의 순차 호출이 깨지거나 풀 크기를 API 동시 수와 다르게 두면 관문의 동시 실행 제한을 다시 검토한다. [ADR-004](technical-decisions.md#adr-004-외부-api-동시-요청-상한을-수집기-고정-풀-크기로-보장)
- 진료 상태와 가격은 저장된 데이터 기준이다. 상세 수집 범위는 병원급이며 공휴일 목록은 설정으로 관리한다.
- 병원 좌표는 숫자 열을 사용한다. 위치 조회에는 B-tree 복합 인덱스 `(snapshot_id, latitude, longitude)`를 쓰고 공간 인덱스는 쓰지 않는다. 인덱스가 읽는 항목 수는 원의 넓이가 아니라 위도 띠의 병원 수에 비례한다. 실행 계획은 MySQL 8.4.11에서 확인했고 로컬 개발 DB(8.0.44)에서는 확인하지 않았다. [EXP-003](benchmark-results.md#1차-측정-병원-위치-조건-쿼리와-위치-인덱스)

## 향후 검토 (To-Be)

다음 항목은 조건부 검토 대상이다. 채택 상태와 판단 기준은 [ADR](technical-decisions.md), 측정 절차는 [벤치마크 계획](benchmark-results.md)에 기록한다.

| 검토 항목 | 확인할 조건 |
| --- | --- |
| 고정 풀의 제출량 제한과 집계 단순화 | 단계별 최대 대기 작업·Heap·GC와 실패 감지 후 종료 시간을 측정하고, 공유 상태 변경 비용과 비교한다. |
| 트랜잭션 경계 및 재시작 정책 | 부분 커밋과 정리를 DB 테스트로 확인한다. 중복 실행이나 중간 재시작 요구가 생기면 게시 제어와 재시작 체크포인트를 논의한다. |
| 위치 인덱스 및 집계 비용 | 위치 인덱스는 채택했다. 넓은 반경의 테이블 스캔, 위도 띠가 큰 지역의 인덱스 항목 수, 상세 수집 대상 조회의 계획 변화를 API 부하 측정과 함께 본다. 항목 검색의 집계 비용을 측정한 뒤 사전 집계 후보를 비교한다. |
