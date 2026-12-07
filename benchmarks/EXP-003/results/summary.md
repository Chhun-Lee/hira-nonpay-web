# EXP-003 측정 요약

`scripts/summarize.py`가 `results/<phase>/results.json`에서 생성한다. 시간 단위는 ms, 5회 중앙값이다.
읽은 행 수는 EXPLAIN ANALYZE 접근 노드의 rows×loops(ICP 통과 후 서버로 올라온 행)다.
ICP 시도는 InnoDB `icp_attempts` 변화량으로, 인덱스 범위에서 조건을 평가한 항목 수다.

- before: 측정 중 버퍼 풀 디스크 읽기 0회
- after: 측정 중 버퍼 풀 디스크 읽기 0회
- after-diagnostic: 측정 중 버퍼 풀 디스크 읽기 0회

## 위치 쿼리

| 쿼리 | 단계 | 접근 방식 | 읽은 행 | ICP 시도/통과 | EXPLAIN ANALYZE 중앙값(최소~최대) | 일반 실행 중앙값 | Filter 순서 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 강남역 1km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 75.60 (74.30~76.60) | 71.77 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 병원 기본 | after | hospital range(idx_lat_lng) | hospital 944 | 4,695/944 | 6.39 (6.31~7.14) | 7.41 | - |
| 강남역 1km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 59.90 (59.50~61.00) | 55.64 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 병원 종별(31) | after | hospital range(idx_lat_lng) | hospital 944 | 4,695/944 | 6.56 (6.28~7.00) | 7.15 | cl_cd |
| 강남역 1km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 74.20 (73.30~74.30) | 67.89 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 강남역 1km 병원 openNow(병원급) | after | hospital range(idx_lat_lng) | hospital 944 | 4,695/944 | 5.37 (5.02~6.44) | 5.16 | cl_cd |
| 강남역 1km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.87 (6.64~7.36) | 6.32 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 가격 HE1110000 | after | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.79 (6.64~7.88) | 6.16 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.70 (25.40~33.80) | 24.64 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 가격 PDZ010000 | after | h range(idx_lat_lng) → p eq_ref(uk_price) | h 944 / p 7 | 4,695/944 | 6.94 (6.68~7.60) | 7.08 | - |
| 강남역 5km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 83.60 (82.00~100.00) | 82.47 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 병원 기본 | after | hospital range(idx_lat_lng) | hospital 4,931 | 15,829/4,931 | 26.70 (25.80~27.70) | 27.81 | - |
| 강남역 5km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 65.70 (64.10~72.20) | 62.17 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 병원 종별(31) | after | hospital range(idx_lat_lng) | hospital 4,931 | 15,829/4,931 | 25.90 (24.70~30.30) | 24.64 | cl_cd |
| 강남역 5km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 77.10 (76.40~78.20) | 73.29 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 강남역 5km 병원 openNow(병원급) | after | hospital range(idx_lat_lng) | hospital 4,931 | 15,829/4,931 | 20.20 (19.60~28.30) | 19.68 | cl_cd |
| 강남역 5km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 7.17 (6.65~9.98) | 6.74 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 가격 HE1110000 | after | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.74 (6.60~9.51) | 6.88 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.80 (24.90~26.30) | 24.70 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 가격 PDZ010000 | after | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.80 (25.40~26.30) | 24.56 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 121.00 (118.00~122.00) | 115.39 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 병원 기본 | after | hospital scan | hospital 159,734 | 0/0 | 129.00 (124.00~132.00) | 122.25 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 84.60 (84.00~85.50) | 82.92 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 병원 종별(31) | after | hospital scan | hospital 159,734 | 0/0 | 84.80 (82.90~86.50) | 83.46 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 93.60 (93.20~95.60) | 91.39 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 강남역 20km 병원 openNow(병원급) | after | hospital scan | hospital 159,734 | 0/0 | 96.00 (93.90~109.00) | 92.72 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 강남역 20km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.86 (6.82~6.97) | 9.76 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 가격 HE1110000 | after | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 7.28 (7.21~7.57) | 7.50 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 26.50 (25.70~30.30) | 25.90 | distance → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 가격 PDZ010000 | after | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 26.20 (25.30~26.30) | 26.39 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 74.10 (73.30~76.00) | 69.31 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 병원 기본 | after | hospital range(idx_lat_lng) | hospital 29 | 251/29 | 0.34 (0.29~0.42) | 0.62 | - |
| 홍천읍 1km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 58.70 (56.40~59.40) | 54.23 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 병원 종별(31) | after | hospital range(idx_lat_lng) | hospital 29 | 251/29 | 0.30 (0.29~0.37) | 0.39 | cl_cd |
| 홍천읍 1km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 73.70 (72.90~74.20) | 67.98 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 홍천읍 1km 병원 openNow(병원급) | after | hospital range(idx_lat_lng) | hospital 29 | 251/29 | 0.28 (0.28~0.32) | 0.34 | cl_cd |
| 홍천읍 1km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 7.16 (6.63~7.37) | 6.24 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 가격 HE1110000 | after | h range(idx_lat_lng) → p eq_ref(uk_price) | h 29 / p 1 | 251/29 | 0.37 (0.33~0.38) | 0.43 | - |
| 홍천읍 1km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.40 (24.80~26.20) | 25.19 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 가격 PDZ010000 | after | h range(idx_lat_lng) → p eq_ref(uk_price) | h 29 / p 1 | 251/29 | 0.37 (0.34~0.41) | 0.40 | - |
| 홍천읍 5km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 76.20 (72.20~81.10) | 70.29 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 병원 기본 | after | hospital range(idx_lat_lng) | hospital 52 | 2,881/52 | 1.81 (1.77~1.90) | 2.03 | - |
| 홍천읍 5km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 60.30 (57.30~70.60) | 56.73 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 병원 종별(31) | after | hospital range(idx_lat_lng) | hospital 52 | 2,881/52 | 1.88 (1.70~2.10) | 2.07 | cl_cd |
| 홍천읍 5km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 74.10 (72.60~76.50) | 68.81 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 홍천읍 5km 병원 openNow(병원급) | after | hospital range(idx_lat_lng) | hospital 52 | 2,881/52 | 1.75 (1.70~1.77) | 1.66 | cl_cd |
| 홍천읍 5km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 7.31 (6.56~9.90) | 6.26 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 가격 HE1110000 | after | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.76 (6.69~6.98) | 6.19 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.20 (24.30~25.50) | 29.44 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 가격 PDZ010000 | after | h range(idx_lat_lng) → p eq_ref(uk_price) | h 52 / p 1 | 2,881/52 | 1.88 (1.78~2.19) | 1.79 | - |
| 홍천읍 20km 병원 기본 | before | hospital scan | hospital 159,734 | 0/0 | 74.00 (73.30~74.90) | 71.60 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 병원 기본 | after | hospital range(idx_lat_lng) | hospital 88 | 19,409/88 | 10.30 (10.00~10.40) | 14.17 | - |
| 홍천읍 20km 병원 종별(31) | before | hospital scan | hospital 159,734 | 0/0 | 60.10 (58.30~69.30) | 55.00 | cl_cd → snapshot_id → distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 병원 종별(31) | after | hospital range(idx_lat_lng) | hospital 88 | 19,409/88 | 10.60 (10.10~12.40) | 10.88 | cl_cd |
| 홍천읍 20km 병원 openNow(병원급) | before | hospital scan | hospital 159,734 | 0/0 | 75.10 (73.90~75.80) | 70.56 | snapshot_id → distance → latitude BETWEEN → longitude BETWEEN → cl_cd |
| 홍천읍 20km 병원 openNow(병원급) | after | hospital range(idx_lat_lng) | hospital 88 | 19,409/88 | 10.30 (9.75~11.00) | 10.59 | cl_cd |
| 홍천읍 20km 가격 HE1110000 | before | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 7.02 (6.95~7.20) | 7.48 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 가격 HE1110000 | after | p ref(uk_price) → h eq_ref(uk) | p 1,020 / h 1,020 | 0/0 | 6.94 (6.68~7.53) | 6.81 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 가격 PDZ010000 | before | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 29.50 (27.00~41.30) | 27.49 | distance → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 가격 PDZ010000 | after | p ref(uk_price) → h eq_ref(uk) | p 3,906 / h 3,906 | 0/0 | 25.00 (24.70~25.30) | 23.39 | distance → latitude BETWEEN → longitude BETWEEN |

## 진단 변형(애플리케이션 SQL 아님)

| 쿼리 | 단계 | 접근 방식 | 읽은 행 | ICP 시도/통과 | EXPLAIN ANALYZE 중앙값(최소~최대) | 일반 실행 중앙값 | Filter 순서 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 강남역 1km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 76.40 (73.70~77.90) | 70.76 | snapshot_id → distance |
| 강남역 1km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 944 | 79,867/944 | 42.20 (40.70~42.80) | 43.28 | - |
| 강남역 1km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 65.30 (64.70~66.20) | 62.65 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 강남역 1km 진단: 거리 조건 없음 | after | hospital range(idx_lat_lng) | hospital 992 | 4,695/992 | 6.72 (6.47~9.72) | 7.52 | - |
| 강남역 5km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 79.80 (79.40~80.30) | 77.49 | snapshot_id → distance |
| 강남역 5km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 4,931 | 79,867/4,931 | 53.30 (51.40~54.20) | 52.20 | - |
| 강남역 5km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 74.90 (73.80~120.00) | 70.37 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 강남역 5km 진단: 거리 조건 없음 | after | hospital range(idx_lat_lng) | hospital 5,424 | 15,829/5,424 | 26.20 (25.90~27.10) | 27.04 | - |
| 강남역 20km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 106.00 (101.00~107.00) | 99.34 | snapshot_id → distance |
| 강남역 20km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 25,400 | 79,867/25,400 | 105.00 (104.00~107.00) | 103.15 | - |
| 강남역 20km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 110.00 (109.00~129.00) | 106.08 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 강남역 20km 진단: 거리 조건 없음 | after | hospital scan | hospital 159,734 | 0/0 | 113.00 (111.00~128.00) | 107.77 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 73.60 (72.30~74.20) | 69.33 | snapshot_id → distance |
| 홍천읍 1km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 29 | 79,867/29 | 38.40 (36.50~38.90) | 39.17 | - |
| 홍천읍 1km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 61.20 (60.50~62.20) | 57.21 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 1km 진단: 거리 조건 없음 | after | hospital range(idx_lat_lng) | hospital 45 | 251/45 | 0.41 (0.37~0.51) | 0.52 | - |
| 홍천읍 5km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 72.90 (71.90~76.60) | 68.52 | snapshot_id → distance |
| 홍천읍 5km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 52 | 79,867/52 | 38.50 (37.50~39.70) | 37.71 | - |
| 홍천읍 5km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 62.80 (62.30~62.90) | 58.12 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 5km 진단: 거리 조건 없음 | after | hospital range(idx_lat_lng) | hospital 53 | 2,881/53 | 2.43 (2.13~2.55) | 2.71 | - |
| 홍천읍 20km 진단: 박스 없음 | before | hospital scan | hospital 159,734 | 0/0 | 73.20 (72.90~94.60) | 70.88 | snapshot_id → distance |
| 홍천읍 20km 진단: 박스 없음 | after | hospital ref(idx_lat_lng) | hospital 88 | 79,867/88 | 39.00 (36.60~40.90) | 38.53 | - |
| 홍천읍 20km 진단: 거리 조건 없음 | before | hospital scan | hospital 159,734 | 0/0 | 67.70 (66.80~75.90) | 65.22 | snapshot_id → latitude BETWEEN → longitude BETWEEN |
| 홍천읍 20km 진단: 거리 조건 없음 | after | hospital range(idx_lat_lng) | hospital 303 | 19,409/303 | 13.80 (13.40~18.90) | 14.60 | - |

## 인덱스 추가 후 진단 변형(애플리케이션 SQL 아님)

| 쿼리 | 단계 | 접근 방식 | 읽은 행 | ICP 시도/통과 | EXPLAIN ANALYZE 중앙값(최소~최대) | 일반 실행 중앙값 | Filter 순서 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 강남역 1km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital range(idx_lat_lng) | hospital 944 | 4,695/944 | 7.33 (7.07~8.38) | 8.16 | - |
| 강남역 5km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital range(idx_lat_lng) | hospital 4,931 | 15,829/4,931 | 27.40 (27.20~28.20) | 29.41 | - |
| 강남역 20km 진단: 인덱스 강제 | after-diagnostic | hospital range(idx_lat_lng) | hospital 25,400 | 34,608/25,400 | 101.00 (98.60~102.00) | 102.03 | - |
| 강남역 20km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital scan | hospital 159,734 | 0/0 | 121.00 (120.00~123.00) | 116.25 | snapshot_id → latitude BETWEEN → longitude BETWEEN → distance |
| 강남역 20km 진단: 박스 뒤 거리 + 인덱스 강제 | after-diagnostic | hospital range(idx_lat_lng) | hospital 25,400 | 34,608/25,400 | 106.00 (105.00~108.00) | 107.76 | - |
| 홍천읍 1km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital range(idx_lat_lng) | hospital 29 | 251/29 | 0.39 (0.34~0.39) | 0.50 | - |
| 홍천읍 5km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital range(idx_lat_lng) | hospital 52 | 2,881/52 | 2.17 (2.08~2.30) | 2.75 | - |
| 홍천읍 20km 진단: 거리 조건을 박스 뒤로 | after-diagnostic | hospital range(idx_lat_lng) | hospital 88 | 19,409/88 | 12.90 (12.80~13.80) | 13.56 | - |

## snapshot_id 선두 쿼리(부수 효과)

| 쿼리 | 단계 | 접근 방식 | 읽은 행 | ICP 시도/통과 | EXPLAIN ANALYZE 중앙값(최소~최대) | 일반 실행 중앙값 | Filter 순서 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| count-snapshot | before | hospital covering scan(uk) | hospital 159,734 | 0/0 | 22.50 (22.00~22.90) | 14.42 | snapshot_id |
| count-snapshot | after | hospital covering lookup(idx_lat_lng) | hospital 79,867 | 0/0 | 7.89 (7.85~8.61) | 5.46 | - |
| detail-targets | before | hospital scan | hospital 159,734 | 0/0 | 33.40 (32.70~35.80) | 38.25 | snapshot_id → cl_cd |
| detail-targets | after | hospital ref(idx_lat_lng) | hospital 79,867 | 0/0 | 85.30 (83.50~88.90) | 81.26 | cl_cd |
| regions | before | hospital scan | hospital 159,734 | 0/0 | 101.00 (92.60~110.00) | 88.34 | snapshot_id |
| regions | after | hospital scan | hospital 159,734 | 0/0 | 92.30 (88.30~94.00) | 87.22 | snapshot_id |
| unmatched-ykiho | before | p covering lookup(idx_price_ykiho) → h Single-row covering index lookup(uk) | p 194,022 / h 194,022 | 0/0 | 71.00 (70.10~71.90) | 49.22 | - |
| unmatched-ykiho | after | p covering lookup(idx_price_ykiho) → h Single-row covering index lookup(uk) | p 194,022 / h 194,022 | 0/0 | 70.00 (69.60~72.20) | 50.68 | - |

## 적재·정리 비용

| 단계 | 행 | 문장 | 적재 문장 실행 합 중앙값(최소~최대) | 정리 DELETE 중앙값(최소~최대) |
| --- | ---: | ---: | ---: | ---: |
| before | 79,867 | 80 | 2661.0 (2574.6~3214.2) | 854.5 (794.1~1401.5) |
| after | 79,867 | 80 | 2955.6 (2930.1~2974.3) | 974.2 (850.6~1039.2) |
