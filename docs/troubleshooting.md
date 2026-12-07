# 트러블슈팅

발생 환경과 근거가 있는 사례를 기록한다. 로그 원문을 확인할 수 없는 과거 사례는 근거가 남은 커밋을 적는다. 새 사례에는 환경·커밋, 관찰 현상, 재현과 로그, 원인과 내부 동작, 대안, 해결 과정과 결과, 재발 방지, 관련 코드·테스트를 남긴다. 서비스 키와 민감한 원본 값은 기록에서 제거한다.

## 실제 수집에서 관찰된 문제

### 게이트웨이 04·05 오류 한 번에 전국 수집이 중단됨

- **환경과 현상** 2026-10-03 수집 이력에서 공공데이터포털 게이트웨이의 `04` 또는 `05`를 한 번 만나면 전국 수집 전체가 실패했다. 당시 원본 로그와 발생 횟수는 미확인이다. 발생 이력은 커밋 `30b87ee`에 남아 있다.
- **재현 방법과 지표** `HiraClientTest`의 게이트웨이 XML 픽스처 `gateway-error-04.xml`, `gateway-error-05.xml`을 테스트 서버에서 응답해 예외 분류를 확인한다. 반복 시 재시도 횟수, 최종 상태, 이전 ACTIVE 유지 여부를 기록한다.
- **원인과 내부 동작** 게이트웨이 오류는 HTTP 상태만으로 구분하기 어렵다. `HiraApiCaller`가 본문 루트 `OpenAPI_ServiceResponse`와 `returnReasonCode`를 읽고 `HiraGatewayException`을 만든다. 재시도 가능한 예외만 `HiraCallGate`의 `RetryTemplate` 조건을 통과한다. 기존 분류에서는 두 코드가 즉시 실패해 배치 종료 경로로 이어졌다.
- **대안과 해결 과정** 모두 재시도, 즉시 종료 유지, 일시적 코드의 제한 재시도를 고려할 수 있다. 수정은 일시적 `04`·`05`를 `23`과 함께 백오프 재시도 대상으로 분류하는 방식으로 이뤄졌다. `22`와 `30`은 즉시 종료한다.
- **결과와 재발 방지** 픽스처 테스트가 새 분류를 검증한다. 실제 전국 수집 성공률에 미친 영향은 미측정이다. 코드별 재시도 수와 최종 실패 사유를 보고, 응답 형태가 바뀌면 픽스처를 보강한다. [오류 분류 코드](../src/main/java/dev/chhun/hospitalcompare/hira/exception/HiraGatewayException.java) · [HiraClientTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraClientTest.java) · [XML 픽스처](../src/test/resources/fixtures/hira/)

### 읽기 제한과 재시도 동안 진행이 멈춘 것처럼 보임

- **환경과 현상** 병원정보 전국 수집의 초기 10초 읽기 제한에서 재시도가 잦았고, 재시도 원인이 로그에 노출되지 않아 대기 중인 페이지의 진행을 구분하기 어려웠다. 당시 실행은 커밋 `923d43d`, `ab66d9f`에 남아 있다. 타임아웃 횟수와 당시 로그 원문은 미확인이다.
- **재현 방법과 지표** 테스트 서버에서 읽기 제한을 넘는 응답을 반환한다. 재시도 중인 시도 번호, 실패 사유와 WARN 횟수를 확인한다. HTTP 헤더 수신 후 본문 전송 중 연결이 닫히는 경로도 기존 테스트에서 재현한다.
- **원인과 내부 동작** 읽기 제한을 넘는 호출은 I/O 실패로 분류된다. 백오프와 재시도는 해당 워커에서 이어지므로 외부에서는 한 페이지가 오래 대기하는 것처럼 보인다. `RestClient`는 본문 읽기 중 발생한 I/O 예외를 일반 `RestClientException`으로 감쌀 수 있어 호출부가 원인 사슬의 `IOException`도 확인한다.
- **대안과 해결 과정** 읽기 제한을 유지하고 재시도 로그만 추가하거나, 제한 조정과 로그 보강을 함께 적용할 수 있다. 현재 병원 목록 설정은 읽기 제한 30초를 사용한다. `ab66d9f`에서 실제 재시도할 실패를 기록하는 `RetryListener`를 적용했고, `7aa2858`에서 본문 읽기 중 I/O 실패도 재시도 분류에 포함시켰다.
- **결과와 재발 방지** 기존 테스트는 시도 번호와 사유, 최종 예외 전달, 읽기 중 단절 분류를 검증한다. 새 타임아웃과 로그 정책의 운영 효과는 추가 측정 대상이다. 제한 변경 시 정상 응답시간과 재시도, 종료 시간을 함께 확인한다. [과거 실측 요약](benchmark-results.md#exp-000-전국-병원-목록-수집-탐색-기록) · [HiraApiCaller](../src/main/java/dev/chhun/hospitalcompare/hira/client/HiraApiCaller.java) · [HiraCallGateTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraCallGateTest.java) · [HiraClientTest](../src/test/java/dev/chhun/hospitalcompare/hira/client/HiraClientTest.java)

### 비급여 시도 통계에서 충북 접미사 매핑 누락

- **환경과 현상** 2026-10-03 비급여 시험 수집에서 알려지지 않은 `Ccb`가 486개 항목에 나타났다. 수치의 근거는 `6a82962`의 실행 요약이며 원본 로그는 미확인이다.
- **재현 방법과 지표** 시도 통계 응답에 `Ccb` 접미사가 있는 고정 입력을 주고, 인식 여부와 충북 표시를 확인한다. 실제 수집에서는 알 수 없는 접미사와 해당 항목 수를 확인한다.
- **원인과 내부 동작** 안내 문서의 `Ccbk` 표기와 수집 응답의 `Ccb`가 달랐다. `NonpayStatFlattener`와 조회의 `SidoSuffix` 매핑이 시도 식별에 사용하는 접미사는 응답의 실제 표기와 일치해야 한다.
- **대안과 해결 과정** 기존 가이드 표기 유지, 두 값을 모두 표준 키로 정규화, 실제로 관측된 표기 사용이 가능하다. `6a82962`에서 실제 응답 키인 `Ccb`를 인식하도록 변경했고, 현행 조회도 시도 코드 `330000`을 `Ccb`에 연결한다.
- **결과와 재발 방지** `StatDimensionTest`는 `Ccb`의 인식과 충북 표시를, `SidoSuffixTest`는 시도 코드에 매핑된 접미사의 유효성을 확인한다. 새로운 미지 접미사가 관측되면 원본의 정제된 샘플과 기존 매핑의 호환성을 함께 점검한다. [StatDimension](../src/main/java/dev/chhun/hospitalcompare/nonpay/entity/StatDimension.java) · [SidoSuffix](../src/main/java/dev/chhun/hospitalcompare/nonpay/service/SidoSuffix.java) · [StatDimensionTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/entity/StatDimensionTest.java) · [SidoSuffixTest](../src/test/java/dev/chhun/hospitalcompare/nonpay/service/SidoSuffixTest.java)

## 테스트에서 의도적으로 재현한 실패

### 한 페이지의 일 한도 오류와 나머지 작업 취소

- **환경과 현상** `HospitalCollectorCancellationTest`는 WireMock과 Testcontainers MySQL을 사용한다. 실패한 수집이 늦은 페이지까지 계속 호출하는 회귀를 잡는 시나리오다.
- **재현 방법과 지표** 테스트는 10건을 2건 단위 5페이지로 구성한다. 2페이지에는 300ms 뒤 `22`를, 3~5페이지에는 3초 지연을 준다. `FAILED`, 실패 사유의 `22`, 전체 경과 3초 미만과 지연 페이지의 호출 최대 1회를 단언한다. 수치는 테스트의 주입값과 판정 기준이다.
- **원인과 내부 동작** 제출 순서대로 대기하면 느린 선행 작업이 뒤 작업의 실패 확인을 늦출 수 있다. 취소의 인터럽트는 HTTP 대기 또는 백오프의 종료 경로에 전달되어야 한다.
- **대안과 해결 과정** 전체 작업 완료를 기다리거나, 완료 순서로 실패를 확인해 작업을 취소할 수 있다. 기존 코드는 두 번째 방식으로 `Future.cancel(true)`를 요청한 뒤 Executor가 종료될 때까지 기다린다. 취소 회귀 사례는 `8ef0f42`에서 추가됐다.
- **결과와 재발 방지** 위 단언으로 지연 응답 중 실패 처리를 확인한다. 다른 I/O 특성에서 감지부터 종료까지의 시간은 [EXP-001](benchmark-results.md#exp-001-고정-풀-수집의-기준선과-실패-종료)에서 측정할 계획이다. [취소 경로](../src/main/java/dev/chhun/hospitalcompare/collector/service/FailFastTasks.java) · [취소 테스트](../src/test/java/dev/chhun/hospitalcompare/collector/service/HospitalCollectorCancellationTest.java)

### 게시 후 비급여 정리·정보성 집계 실패

- **환경과 현상** `NonpayCollectorResilienceTest`는 MySQL 통합 테스트에서 병원 매칭 집계, 이전 행 정리, 품질 이슈 집계 호출의 예외를 주입한다.
- **재현 방법과 지표** 비급여 적재와 활성화 조건을 충족시킨 다음 각 부가 작업을 개별 실패시킨다. 결과가 ACTIVE인지, 매칭은 `null`, 정리 건수는 0, 품질 집계는 빈 맵으로 표현되는지 실패 경로별로 확인한다.
- **원인과 내부 동작** 상태 전환은 부가 작업보다 먼저 끝나는 별도 트랜잭션이다. 이후 예외를 결과까지 전파하면 이미 게시된 데이터에 대한 호출 결과가 실패로 보일 수 있다.
- **대안과 해결 과정** 게시 전 모두 수행해 실패에 함께 영향을 주거나, 상태를 먼저 결정하고 부가 작업을 개별 처리할 수 있다. `d4c9a2f`는 두 번째 경계를 적용했다.
- **결과와 재발 방지** 기존 테스트가 예외 경로의 ACTIVE와 반환 지표를 검증한다. 실제 실행은 WARN과 다음 실행의 정리 결과를 확인한다. 병원 목록의 게시 후 오류 경로는 구현이 다르므로 정합성 확인 시 별도로 본다. [NonpayCollector](../src/main/java/dev/chhun/hospitalcompare/collector/service/NonpayCollector.java) · [NonpayCollectorResilienceTest](../src/test/java/dev/chhun/hospitalcompare/collector/service/NonpayCollectorResilienceTest.java)

## 개발 측정에서 확인한 문제

### 반경 조회가 반경과 관계없이 테이블 전체를 읽음

- **환경과 현상** 2026-12-08 로컬 개발 DB 덤프를 MySQL 8.4.11 컨테이너에 복원해 `4b11a4d`의 반경 SQL을 측정했다. 병원 반경 조회 18개가 위치(강남역·홍천읍)와 반경(1·5·20km)에 관계없이 두 스냅샷의 159,734행을 테이블 스캔했다. 원 안에 29곳뿐인 홍천읍 1km도 74.1ms가 걸렸다. 운영 환경에서 관찰한 문제는 아니다.
- **재현 방법과 지표** [benchmarks/EXP-003](../benchmarks/EXP-003/README.md)의 SQL을 `EXPLAIN ANALYZE`로 실행해 접근 방식, 읽은 행, Filter 순서를 본다. 박스만 뺀 SQL과 거리 조건만 뺀 SQL의 시간을 기본 SQL과 비교한다.
- **원인과 내부 동작** hospital에는 반경 조건이나 `snapshot_id`로 시작하는 인덱스가 없었다. 파생 테이블이 병합된 Filter는 `snapshot_id → 거리 → 위도 → 경도` 순서였다. 그래서 박스가 거리 계산 횟수를 줄이지 못했다. 박스를 빼도 시간이 같았고, 거리 조건을 빼면 1km에서 10~13ms 줄었다.
- **대안과 해결 과정** 현행 유지, `(snapshot_id, latitude, longitude)` B-tree, 컬럼 순서 변경, SPATIAL 인덱스, 거리 조건 위치 변경을 비교했다. `4c85991`에서 B-tree 인덱스만 추가하고 SQL은 유지했다. 조건 위치를 바꾸는 방안은 인덱스 범위 접근에서 이득이 없었다. [ADR-003](technical-decisions.md#adr-003-위치-검색과-집계의-성능-개선-조건)
- **결과와 재발 방지** 같은 덤프에서 1km는 강남역 75.6 → 6.39ms, 홍천읍 74.1 → 0.34ms가 됐다. 강남역 20km는 테이블 스캔으로 남았고, 상세 수집 대상 조회는 33.4 → 85.3ms로 느려졌다. `HospitalLocationIndexEvolutionTest`가 기존 테이블에서의 인덱스 생성과 컬럼 순서를, `HospitalNearbyPlanTest`가 1km 조회의 범위 접근을 검사한다. [측정 결과](benchmark-results.md#1차-측정-병원-위치-조건-쿼리와-위치-인덱스) · [HospitalLocationIndexEvolutionTest](../src/test/java/dev/chhun/hospitalcompare/hospital/entity/HospitalLocationIndexEvolutionTest.java) · [HospitalNearbyPlanTest](../src/test/java/dev/chhun/hospitalcompare/hospital/repository/HospitalNearbyPlanTest.java)

## 잠재 위험과 확인 계획

| 검토 항목 | 근거와 확인 방법 |
| --- | --- |
| 두 수집기의 동시 실행 | `startStage`는 같은 출처의 STAGE를 실패 처리한다. 격리된 DB에서 두 실행의 시작·게시가 겹칠 때 상태와 데이터가 어떻게 남는지 확인한다. 운영 요구가 생기면 실행 제어를 논의한다. |
| 취소 후 느린 종료 또는 대기 작업 증가 | 인터럽트에 늦게 반응하는 I/O와 한꺼번에 제출한 작업이 원인 후보이다. [EXP-001](benchmark-results.md#exp-001-고정-풀-수집의-기준선과-실패-종료)에서 종료 시각, 대기 작업, Heap을 기록한다. |
| 부분 적재나 응답 페이지 변동 | 페이지 적재 커밋과 게시 커밋의 경계를 확인하고, 예상 키 집합과 실제 행의 누락·중복을 비교한다. [EXP-002](benchmark-results.md#exp-002-jdbc-batch-적재와-게시-정합성) |
| 큰 반경에서 조인·거리 계산·집계 비용 증가 | 위치 인덱스를 추가한 뒤에도 강남역 20km 병원 조회는 테이블 스캔(84.8~129ms)이다. 위도 띠가 큰 지역은 결과보다 많은 인덱스 항목을 읽는다(홍천읍 20km 88곳에 19,409항목). API 부하에서 넓은 반경의 지연과 항목 검색 집계를 측정한다. [EXP-003](benchmark-results.md#exp-003-반경-조회와-집계-실행-계획) |
| 상세 수집 대상 조회의 계획 변화 | 위치 인덱스 추가 뒤 `findDetailTargets`가 테이블 스캔에서 새 인덱스 `ref`로 바뀌어 33.4 → 85.3ms가 됐다. 상세 수집 1회에 한 번 실행된다. 상세 수집 시간에서 비중이 커지면 힌트를 검토한다. [ADR-003](technical-decisions.md#adr-003-위치-검색과-집계의-성능-개선-조건) |
