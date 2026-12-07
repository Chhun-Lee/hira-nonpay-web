SELECT COUNT(DISTINCT p.ykiho) FROM nonpay_price p
WHERE p.snapshot_id = 12
  AND NOT EXISTS (SELECT 1 FROM hospital h WHERE h.ykiho = p.ykiho AND h.snapshot_id = 7);
