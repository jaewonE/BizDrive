ALTER TABLE expense ADD COLUMN IF NOT EXISTS erp_account text;
ALTER TABLE expense ADD COLUMN IF NOT EXISTS erp_sub_account text;
