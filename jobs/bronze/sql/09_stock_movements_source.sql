-- Runs in Postgres. {newest} is the newest updated_at already in Bronze.
SELECT * FROM stock_movements WHERE updated_at > '{newest}'
