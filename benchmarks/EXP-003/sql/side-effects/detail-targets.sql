SELECT ykiho, cl_cd FROM hospital
WHERE snapshot_id = 7 AND cl_cd IN ('01', '11', '21', '28', '29', '41', '92')
ORDER BY ykiho;
