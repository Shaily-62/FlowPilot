-- Paytm FlowPilot schema (PostgreSQL / Supabase). All data in the demo is SYNTHETIC; the wallet is a SIMULATED ledger.
create extension if not exists "pgcrypto";

create type user_role as enum ('merchant', 'gig', 'partner');
create type batch_status as enum ('previewed', 'confirmed', 'rejected', 'expired');
create type action_status as enum ('proposed', 'pending', 'success', 'failed', 'expired');
create type review_status as enum ('pending', 'reviewed', 'dismissed', 'resolved');

create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  role user_role not null,
  full_name text not null check (length(full_name) between 1 and 120),
  language text not null default 'en',
  is_demo boolean not null default false,
  onboarded_at timestamptz,
  created_at timestamptz not null default now()
);

create table businesses (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references profiles(id) on delete cascade,
  name text not null,
  category text not null check (category in ('grocery','retail','restaurant','tailoring','services','other')),
  size text check (size in ('micro','small','medium')),
  approx_monthly_sales numeric(14,2) check (approx_monthly_sales >= 0),
  expense_profile text,
  safety_buffer numeric(14,2) not null default 0 check (safety_buffer >= 0),
  created_at timestamptz not null default now()
);
create index on businesses(owner_id);

create table gig_profiles (
  user_id uuid primary key references profiles(id) on delete cascade,
  work_category text not null check (work_category in ('delivery','ride_hailing','freelance','domestic_services','other')),
  platform text,
  income_estimate numeric(14,2) check (income_estimate >= 0),
  income_estimate_period text check (income_estimate_period in ('daily','weekly','monthly')),
  monthly_essentials numeric(14,2) not null default 0 check (monthly_essentials >= 0),
  existing_savings numeric(14,2) not null default 0 check (existing_savings >= 0),
  reserve_months numeric(4,1) not null default 3 check (reserve_months >= 0)
);

create table consent_records (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  purpose text not null check (purpose in ('data_processing','file_import','ai_assistant','wallet_demo')),
  granted boolean not null,
  policy_version text not null,
  created_at timestamptz not null default now()
);
create index on consent_records(user_id, purpose, created_at desc);

create table upload_batches (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  business_id uuid references businesses(id) on delete cascade,
  doc_type text not null,
  file_name text not null,
  file_sha256 text not null,
  file_size_bytes integer not null check (file_size_bytes > 0),
  status batch_status not null default 'previewed',
  rows_read integer not null default 0,
  rows_accepted integer not null default 0,
  rows_rejected integer not null default 0,
  rows_duplicate integer not null default 0,
  column_mapping jsonb not null default '{}',
  warnings jsonb not null default '[]',
  created_at timestamptz not null default now(),
  confirmed_at timestamptz,
  unique (user_id, file_sha256, doc_type)           -- the same file cannot be imported twice
);
-- File metadata above; structured records below. Raw rows are kept only for rejected rows (data minimisation).
create table rejected_rows (
  id uuid primary key default gen_random_uuid(),
  batch_id uuid not null references upload_batches(id) on delete cascade,
  row_number integer not null,
  reasons jsonb not null,
  raw jsonb not null
);

create table sales_transactions (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references businesses(id) on delete cascade,
  batch_id uuid references upload_batches(id) on delete set null,
  txn_id text not null,
  txn_date date not null,
  amount numeric(14,2) not null check (amount > 0),
  payment_method text,
  status text not null default 'success',
  description text,
  category text,
  source_row integer,
  source_ref text,
  unique (business_id, txn_id)
);
create index on sales_transactions(business_id, txn_date);

create table settlements (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references businesses(id) on delete cascade,
  batch_id uuid references upload_batches(id) on delete set null,
  settlement_ref text not null,
  settlement_date date not null,
  sales_date date,
  gross_amount numeric(14,2),
  fee numeric(14,2),
  tax numeric(14,2),
  net_amount numeric(14,2) not null,
  txn_ids text[],
  source_row integer,
  unique (business_id, settlement_ref)
);
create index on settlements(business_id, settlement_date);

create table reconciliation_items (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references businesses(id) on delete cascade,
  settlement_ref text,
  status text not null check (status in ('matched','probable','short','excess','missing_settlement','unmatched_settlement','duplicate_settlement','needs_review')),
  sales_gross numeric(14,2), expected_net numeric(14,2), received_net numeric(14,2), difference numeric(14,2),
  confidence numeric(3,2) check (confidence between 0 and 1),
  evidence jsonb not null default '[]',
  review review_status not null default 'pending',
  created_at timestamptz not null default now()
);
create index on reconciliation_items(business_id, status);

create table expenses (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references profiles(id) on delete cascade,
  business_id uuid references businesses(id) on delete cascade,   -- null for a gig worker's personal expenses
  batch_id uuid references upload_batches(id) on delete set null,
  expense_date date not null,
  amount numeric(14,2) not null check (amount > 0),
  category text, category_source text check (category_source in ('file','model','user')),
  category_confidence numeric(3,2),
  description text, payee text,
  source_row integer, row_key text not null,
  unique (owner_id, row_key)
);
create index on expenses(owner_id, expense_date);

create table payout_records (          -- payables the merchant plans to pay, and platform payouts received by gig workers
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references profiles(id) on delete cascade,
  business_id uuid references businesses(id) on delete cascade,
  direction text not null check (direction in ('payable','received')),
  payee_or_platform text not null,
  kind text,                           -- rent / supplier / salary / platform_payout
  amount numeric(14,2) not null check (amount > 0),
  due_or_paid_date date not null,
  utr text,
  status text not null default 'pending'
);

create table income_records (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  batch_id uuid references upload_batches(id) on delete set null,
  income_date date not null,
  platform text,
  gross_amount numeric(14,2) not null check (gross_amount >= 0),
  incentive numeric(14,2) not null default 0,
  deduction numeric(14,2) not null default 0,
  net_amount numeric(14,2),
  trips integer, hours numeric(5,2),
  source_row integer, row_key text not null,
  unique (user_id, row_key)
);
create index on income_records(user_id, income_date);

create table savings_goals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  name text not null,
  target_amount numeric(14,2) not null check (target_amount > 0),
  saved_amount numeric(14,2) not null default 0 check (saved_amount >= 0),
  target_date date,
  status text not null default 'active' check (status in ('active','achieved','paused'))
);

-- SIMULATED wallet
create table wallet_accounts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  pocket text not null check (pocket in ('main','spending','bills','savings')),
  is_simulated boolean not null default true check (is_simulated),
  unique (user_id, pocket)
);
create table wallet_actions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  kind text not null check (kind in ('savings_allocation','merchant_payout')),
  amount numeric(14,2) not null check (amount > 0),
  fee numeric(14,2) not null default 0 check (fee >= 0),
  source text not null, destination text not null, purpose text not null,
  status action_status not null default 'proposed',
  idempotency_key text,
  adapter text not null default 'simulated_ledger',
  is_simulated boolean not null default true,
  reference text, failure_reason text,
  created_at timestamptz not null default now(),
  unique (user_id, idempotency_key)
);
create table wallet_ledger_entries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  account_id uuid not null references wallet_accounts(id),
  action_id uuid references wallet_actions(id),
  direction text not null check (direction in ('debit','credit')),
  amount numeric(14,2) not null check (amount > 0),
  note text,
  is_simulated boolean not null default true check (is_simulated),
  created_at timestamptz not null default now()
);
create index on wallet_ledger_entries(user_id, created_at desc);

create table recommendations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  persona user_role not null,
  type text not null, title text not null, reason text not null,
  evidence jsonb not null default '[]',
  confidence numeric(3,2) not null check (confidence between 0 and 1),
  source text not null,
  suggested_action jsonb,
  status text not null default 'new' check (status in ('new','viewed','accepted','dismissed','done')),
  created_at timestamptz not null default now()
);
create index on recommendations(user_id, status);

create table forecasts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  kind text not null check (kind in ('sales','gig_income','cashflow')),
  model text not null, horizon_days integer not null,
  metrics jsonb not null default '{}', output jsonb not null, limitations jsonb not null default '[]',
  created_at timestamptz not null default now()
);

create table anomalies (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  subject_table text not null, subject_id uuid,
  occurred_on date, amount numeric(14,2), reasons jsonb not null,
  review review_status not null default 'pending',
  created_at timestamptz not null default now()
);

create table classifier_feedback (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  text text not null, predicted text, corrected text not null,
  created_at timestamptz not null default now()
);

create table ai_conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  question text not null,                 -- sanitised before storage
  intent text, answer text not null, period text,
  llm_provider text not null default 'none', source text not null,
  created_at timestamptz not null default now()
);

create table audit_logs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references profiles(id) on delete set null,
  event text not null, detail jsonb not null default '{}',
  is_simulated boolean not null default true,
  created_at timestamptz not null default now()
);
create index on audit_logs(user_id, created_at desc);
