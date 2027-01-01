-- Runs in Postgres. {newest} is the newest _order_updated_at already in Bronze.
-- Lines have no updated_at. Only their order shows that they changed (planted defect 4).
SELECT l.*, o.updated_at AS _order_updated_at
FROM purchase_order_lines l
JOIN purchase_orders o ON o.po_id = l.po_id
WHERE o.updated_at > '{newest}'
