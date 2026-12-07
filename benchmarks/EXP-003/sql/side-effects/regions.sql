SELECT sido_cd_nm, sggu_cd, sggu_cd_nm, emdong_nm,
       AVG(latitude) AS latitude, AVG(longitude) AS longitude, COUNT(*) AS hospital_count
FROM hospital
WHERE snapshot_id = 7
  AND sggu_cd IS NOT NULL
  AND latitude IS NOT NULL
  AND longitude IS NOT NULL
GROUP BY sido_cd_nm, sggu_cd, sggu_cd_nm, emdong_nm;
