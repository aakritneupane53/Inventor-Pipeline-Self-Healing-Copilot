-- Runs in Postgres. {newest} is the newest updated_at already in Bronze.
SELECT * FROM purchase_orders WHERE updated_at > '{newest}'
