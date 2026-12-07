SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count, distance
FROM (
    SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, doctor_count,
           ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) AS distance
    FROM hospital
    WHERE snapshot_id = 7
      AND latitude BETWEEN 37.65203382089281 AND 37.741966179107195
      AND longitude BETWEEN 127.83197110093388 AND 127.94562889906612
      AND ST_Distance_Sphere(POINT(longitude, latitude), POINT(127.8888, 37.697)) <= 5000
      
) candidate
ORDER BY distance, ykiho
LIMIT 500;
