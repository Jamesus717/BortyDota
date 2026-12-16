-- 2026-12-02: founders premium unlock (schema.sql already has the column for fresh databases). Run once on production D1 (Borty OKs first):
--   npx wrangler d1 execute wpa-profiles --remote --file=db/migrations/0001_stripe_customer.sql
ALTER TABLE users ADD COLUMN stripe_customer_id TEXT;
CREATE INDEX IF NOT EXISTS users_stripe_customer ON users (stripe_customer_id);
