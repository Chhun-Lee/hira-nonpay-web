SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, min_price, max_price, sido_cd,
       distance
FROM (
    SELECT p.ykiho, h.name, h.cl_cd, h.cl_cd_nm, h.address, h.phone, h.latitude, h.longitude,
           p.min_price, p.max_price, p.sido_cd,
           ST_Distance_Sphere(POINT(h.longitude, h.latitude), POINT(127.8888, 37.697)) AS distance
    FROM nonpay_price p
    JOIN hospital h ON h.ykiho = p.ykiho AND h.snapshot_id = 7
    WHERE p.snapshot_id = 12
      AND p.npay_cd = 'PDZ010000'
      AND h.latitude BETWEEN 37.68800676417857 AND 37.70599323582144
      AND h.longitude BETWEEN 127.87743422085572 AND 127.90016577914429
) candidate
WHERE distance <= 1000;
