SELECT ykiho, name, cl_cd, cl_cd_nm, address, phone, latitude, longitude, min_price, max_price, sido_cd,
       distance
FROM (
    SELECT p.ykiho, h.name, h.cl_cd, h.cl_cd_nm, h.address, h.phone, h.latitude, h.longitude,
           p.min_price, p.max_price, p.sido_cd,
           ST_Distance_Sphere(POINT(h.longitude, h.latitude), POINT(127.0276, 37.4979)) AS distance
    FROM nonpay_price p
    JOIN hospital h ON h.ykiho = p.ykiho AND h.snapshot_id = 7
    WHERE p.snapshot_id = 12
      AND p.npay_cd = 'PDZ010000'
      AND h.latitude BETWEEN 37.45293382089281 AND 37.54286617910719
      AND h.longitude BETWEEN 126.97092296219382 AND 127.08427703780619
) candidate
WHERE distance <= 5000;
