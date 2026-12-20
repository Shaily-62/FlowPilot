-- Row Level Security. The FastAPI backend ALSO enforces authorisation on every endpoint; RLS is the second wall.
-- The backend uses the service-role key only server-side and always filters by the verified user id.
create or replace function public.current_role_name() returns user_role
language sql stable security definer set search_path = public as $$ select role from profiles where id = auth.uid() $$;

create or replace function public.owns_business(b uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from businesses where id = b and owner_id = auth.uid()) $$;

-- Tables with a direct user_id / owner_id / id column
do $$
declare t text;
begin
  foreach t in array array['profiles'] loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
create policy profiles_self_select on profiles for select using (id = auth.uid());
create policy profiles_self_update on profiles for update using (id = auth.uid()) with check (id = auth.uid() and role = (select role from profiles where id = auth.uid()));

do $$
declare t text;
begin
  foreach t in array array['gig_profiles','consent_records','upload_batches','income_records','savings_goals','wallet_accounts',
                           'recommendations','forecasts','anomalies','classifier_feedback','ai_conversations'] loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy %I on %I for all using (user_id = auth.uid()) with check (user_id = auth.uid())', t || '_owner', t);
  end loop;
end $$;

alter table expenses enable row level security;
create policy expenses_owner on expenses for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
alter table payout_records enable row level security;
create policy payout_records_owner on payout_records for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

-- Business-tenant tables
alter table businesses enable row level security;
create policy businesses_owner on businesses for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
do $$
declare t text;
begin
  foreach t in array array['sales_transactions','settlements','reconciliation_items'] loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy %I on %I for all using (owns_business(business_id)) with check (owns_business(business_id))', t || '_tenant', t);
  end loop;
end $$;

alter table rejected_rows enable row level security;
create policy rejected_rows_owner on rejected_rows for select using (exists (select 1 from upload_batches b where b.id = batch_id and b.user_id = auth.uid()));

-- Wallet: clients may READ their own records only. All writes go through the backend (service role), which enforces confirmation + idempotency.
alter table wallet_actions enable row level security;
create policy wallet_actions_read on wallet_actions for select using (user_id = auth.uid());
alter table wallet_ledger_entries enable row level security;
create policy wallet_ledger_read on wallet_ledger_entries for select using (user_id = auth.uid());

-- Audit log: users can read their own entries; nobody can update or delete through the API.
alter table audit_logs enable row level security;
create policy audit_read_own on audit_logs for select using (user_id = auth.uid());

-- Partner console: NO policy grants a partner access to any base table above.
-- Partners only call this aggregate function; it returns counts and sums, never rows or identities.
create or replace function public.partner_metrics() returns jsonb
language plpgsql stable security definer set search_path = public as $$
begin
  if current_role_name() is distinct from 'partner' then raise exception 'forbidden' using errcode = '42501'; end if;
  return jsonb_build_object(
    'merchants',        (select count(*) from profiles where role = 'merchant'),
    'gig_workers',      (select count(*) from profiles where role = 'gig'),
    'confirmed_uploads',(select count(*) from upload_batches where status = 'confirmed'),
    'recommendations',  (select count(*) from recommendations),
    'simulated_wallet_actions', (select count(*) from wallet_actions where status = 'success'),
    'simulated_wallet_volume',  (select coalesce(sum(amount), 0) from wallet_actions where status = 'success'),
    'is_demo_data', (select bool_and(is_demo) from profiles));
end $$;
revoke all on function public.partner_metrics() from public;
grant execute on function public.partner_metrics() to authenticated;
