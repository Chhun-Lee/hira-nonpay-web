SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      
) candidate
WHERE distance <= 20000
ORDER BY distance, ykiho
LIMIT 500;
