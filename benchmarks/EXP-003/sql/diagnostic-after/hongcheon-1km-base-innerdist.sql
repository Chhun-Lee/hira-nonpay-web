SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.68800676417857 AND 37.70599323582144
      AND longitude BETWEEN 127.87743422085572 AND 127.90016577914429
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) <= 1000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
