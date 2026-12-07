SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.517135283571236 AND 37.87686471642877
      AND longitude BETWEEN 127.66148419469143 AND 128.11611580530857
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) <= 20000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
