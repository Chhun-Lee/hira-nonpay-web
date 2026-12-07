SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.45293382089281 AND 37.54286617910719
      AND longitude BETWEEN 126.97092296219382 AND 127.08427703780619
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.0276, 37.4979)) <= 5000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
