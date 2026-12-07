SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) AS distance
    FROM hospital FORCE INDEX (idx_hospital_snapshot_lat_lng)
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.318035283571234 AND 37.67776471642877
      AND longitude BETWEEN 126.8008916432658 AND 127.25430835673421
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) <= 20000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
