-- 시군구 중심점(스냅샷 7의 시군구별 좌표 평균)마다 BoundingBox와 같은 식으로 박스를 만들고,
-- 위도 띠(현행 인덱스가 B+Tree에서 읽는 항목), 경도 띠(컬럼 순서를 바꿨을 때 읽을 항목), 박스 안 행 수를 센다.
WITH center AS (
    SELECT sggu_cd, AVG(latitude) AS lat, AVG(longitude) AS lng
    FROM hospital WHERE snapshot_id = 7 AND latitude IS NOT NULL AND sggu_cd IS NOT NULL
    GROUP BY sggu_cd
), radius AS (
    SELECT 1000 AS m UNION ALL SELECT 5000 UNION ALL SELECT 20000
), box AS (
    SELECT c.sggu_cd, r.m, c.lat, c.lng,
           DEGREES(r.m / 6370986) AS dlat,
           DEGREES(ASIN(SIN(r.m / 6370986) / COS(RADIANS(c.lat)))) AS dlng
    FROM center c CROSS JOIN radius r
)
SELECT b.m, b.sggu_cd,
       SUM(h.latitude BETWEEN b.lat - b.dlat AND b.lat + b.dlat) AS lat_strip,
       SUM(h.longitude BETWEEN b.lng - b.dlng AND b.lng + b.dlng) AS lng_strip,
       SUM(h.latitude BETWEEN b.lat - b.dlat AND b.lat + b.dlat
           AND h.longitude BETWEEN b.lng - b.dlng AND b.lng + b.dlng) AS box
FROM box b JOIN hospital h ON h.snapshot_id = 7 AND h.latitude IS NOT NULL
GROUP BY b.m, b.sggu_cd
ORDER BY b.m, b.sggu_cd;
