SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, min_price, max_price, sido_cd,
       distance
FROM (
    SELECT p.ykiho, h.name, h.cl_cd, h.cl_cd_nm, h.address, h.phone, h.latitude, h.longitude,
           p.min_price, p.max_price, p.sido_cd,
           ST_Distance_Sphere(POINT(h.longitude, h.latitude), POINT(127.8888, 37.697)) AS distance
    FROM nonpay_price p
    JOIN hospital h ON h.ykiho = p.ykiho AND h.snapshot_id = 7
    WHERE p.snapshot_id = 12
      AND p.npay_cd = 'HE1110000'
      AND h.latitude BETWEEN 37.517135283571236 AND 37.87686471642877
      AND h.longitude BETWEEN 127.66148419469143 AND 128.11611580530857
) candidate
WHERE distance <= 20000;
