SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.488906764178566 AND 37.50689323582144
      AND longitude BETWEEN 127.0162645930964 AND 127.03893540690362
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) <= 1000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
