-- BoboGears forecast: database setup.
-- Paste this whole file into Supabase > SQL Editor > New query, then click Run.
-- Safe to run again: it only creates what is missing.
--
-- Privacy rule used everywhere: a signed-in person can only read or write
-- rows that belong to a business they are a member of.

-- ─── Businesses and who belongs to them ─────────────────────────────────────
create table if not exists public.businesses (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  created_at  timestamptz not null default now()
);

create table if not exists public.members (
  business_id uuid not null references public.businesses(id) on delete cascade,
  user_id     uuid not null references auth.users(id) on delete cascade,
  role        text not null default 'owner',
  primary key (business_id, user_id)
);

create table if not exists public.invites (
  business_id uuid not null references public.businesses(id) on delete cascade,
  email       text not null,
  primary key (business_id, email)
);

-- Is the signed-in person a member of this business?
create or replace function public.is_member(bid uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.members where business_id = bid and user_id = auth.uid());
$$;

-- Create a business and make the signed-in person its owner, in one step.
create or replace function public.create_business(business_name text)
returns uuid language plpgsql security definer set search_path = public as $$
declare bid uuid;
begin
  if auth.uid() is null then raise exception 'not signed in'; end if;
  insert into public.businesses(name) values (business_name) returning id into bid;
  insert into public.members(business_id, user_id, role) values (bid, auth.uid(), 'owner');
  return bid;
end $$;

-- Join every business that has invited the signed-in person's email.
create or replace function public.accept_invites()
returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  if auth.uid() is null then return 0; end if;
  insert into public.members(business_id, user_id, role)
    select business_id, auth.uid(), 'member' from public.invites
    where lower(email) = lower(auth.jwt() ->> 'email')
  on conflict do nothing;
  get diagnostics n = row_count;
  delete from public.invites where lower(email) = lower(auth.jwt() ->> 'email');
  return n;
end $$;

-- ─── Blinkit data, one copy per business ────────────────────────────────────
create table if not exists public.sales (
  business_id   uuid not null references public.businesses(id) on delete cascade,
  order_id      text not null,
  upc           text not null,
  order_date    date not null,
  product_name  text,
  quantity      integer not null,
  selling_price numeric,
  primary key (business_id, order_id, upc)
);

create table if not exists public.inventory_snapshots (
  business_id  uuid not null references public.businesses(id) on delete cascade,
  generated_on date not null,
  warehouse    text not null,
  upc          text not null,
  item_name    text,
  stock        integer not null default 0,
  incoming     integer not null default 0,
  sold_7d      integer not null default 0,
  sold_15d     integer not null default 0,
  sold_30d     integer not null default 0,
  primary key (business_id, generated_on, warehouse, upc)
);

create table if not exists public.limits (
  business_id   uuid not null references public.businesses(id) on delete cascade,
  read_on       date not null,
  warehouse     text not null,
  upc           text not null,
  product       text,
  current_stock integer,
  min_units     integer not null,
  max_units     integer not null,
  primary key (business_id, read_on, warehouse, upc)
);

-- Every plan the app makes, so it can check itself against what really sold.
create table if not exists public.plans (
  business_id  uuid not null references public.businesses(id) on delete cascade,
  planned_on   date not null,
  warehouse    text not null,
  upc          text not null,
  units_a_day  numeric,
  cover_days   integer,
  cushion      numeric,
  final_order  integer,
  primary key (business_id, planned_on, warehouse, upc)
);

-- ─── Privacy rules (Row Level Security) ─────────────────────────────────────
alter table public.businesses          enable row level security;
alter table public.members             enable row level security;
alter table public.invites             enable row level security;
alter table public.sales               enable row level security;
alter table public.inventory_snapshots enable row level security;
alter table public.limits              enable row level security;
alter table public.plans               enable row level security;

drop policy if exists "members read their business" on public.businesses;
create policy "members read their business" on public.businesses
  for select to authenticated using (public.is_member(id));

drop policy if exists "members rename their business" on public.businesses;
create policy "members rename their business" on public.businesses
  for update to authenticated using (public.is_member(id)) with check (public.is_member(id));

drop policy if exists "see own memberships and teammates" on public.members;
create policy "see own memberships and teammates" on public.members
  for select to authenticated using (user_id = auth.uid() or public.is_member(business_id));

drop policy if exists "members manage invites" on public.invites;
create policy "members manage invites" on public.invites
  for all to authenticated using (public.is_member(business_id)) with check (public.is_member(business_id));

do $$
declare t text;
begin
  foreach t in array array['sales', 'inventory_snapshots', 'limits', 'plans'] loop
    execute format('drop policy if exists "members only" on public.%I', t);
    execute format('create policy "members only" on public.%I for all to authenticated
                    using (public.is_member(business_id)) with check (public.is_member(business_id))', t);
  end loop;
end $$;

-- Signed-in people can use the tables (the rules above still apply);
-- people who are not signed in get nothing.
grant usage on schema public to authenticated;
grant select, insert, update, delete on all tables in schema public to authenticated;
revoke all on all tables in schema public from anon;
revoke execute on function public.create_business(text), public.accept_invites(), public.is_member(uuid) from public, anon;
grant execute on function public.create_business(text), public.accept_invites(), public.is_member(uuid) to authenticated;

-- ─── Chrome extension: link once, then send reports by itself ───────────────
-- The app makes a one-time "link code" for a business. The seller pastes it
-- into the extension. The extension then sends report files with that code,
-- without anyone signing in. Only a fingerprint (hash) of the code is kept,
-- so even someone reading this table can't send files as you.
create table if not exists public.sync_links (
  id          uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  code_hash   bytea not null unique,
  label       text,
  created_by  uuid references auth.users(id) on delete set null,
  created_at  timestamptz not null default now(),
  last_used   timestamptz,
  revoked     boolean not null default false
);

-- Files the extension has sent, waiting for the app to read them.
create table if not exists public.inbox (
  id           bigint generated always as identity primary key,
  business_id  uuid not null references public.businesses(id) on delete cascade,
  link_id      uuid references public.sync_links(id) on delete set null,
  filename     text not null,
  content      bytea not null,
  received_at  timestamptz not null default now(),
  processed_at timestamptz,
  note         text
);
create index if not exists inbox_waiting on public.inbox (business_id) where processed_at is null;

alter table public.sync_links enable row level security;
alter table public.inbox      enable row level security;

drop policy if exists "members see links" on public.sync_links;
create policy "members see links" on public.sync_links
  for select to authenticated using (public.is_member(business_id));
drop policy if exists "members revoke links" on public.sync_links;
create policy "members revoke links" on public.sync_links
  for update to authenticated using (public.is_member(business_id)) with check (public.is_member(business_id));
drop policy if exists "members only" on public.inbox;
create policy "members only" on public.inbox for all to authenticated
  using (public.is_member(business_id)) with check (public.is_member(business_id));

-- Make a new link code for a business (members only). The code is shown once.
create or replace function public.create_sync_code(bid uuid, link_label text default null)
returns text language plpgsql volatile security definer set search_path = public as $$
declare code text;
begin
  if not public.is_member(bid) then raise exception 'not a member of this business'; end if;
  code := 'bgx_' || replace(gen_random_uuid()::text, '-', '') || replace(gen_random_uuid()::text, '-', '');
  insert into public.sync_links(business_id, code_hash, label, created_by)
    values (bid, sha256(convert_to(code, 'UTF8')), link_label, auth.uid());
  return code;
end $$;

-- Which business does this code belong to? Used by the extension to say "Linked to …".
create or replace function public.sync_whoami(code text)
returns text language sql stable security definer set search_path = public as $$
  select b.name from public.sync_links l join public.businesses b on b.id = l.business_id
  where l.code_hash = sha256(convert_to(code, 'UTF8')) and not l.revoked;
$$;

-- The extension sends one file (base64 text). Returns the business name.
create or replace function public.sync_push(code text, filename text, content_b64 text)
returns text language plpgsql volatile security definer set search_path = public as $$
declare l public.sync_links; bname text;
begin
  select * into l from public.sync_links
    where code_hash = sha256(convert_to(code, 'UTF8')) and not revoked;
  if l.id is null then raise exception 'link code not recognised'; end if;
  if length(content_b64) > 20000000 then raise exception 'file too big (15 MB max)'; end if;
  if (select count(*) from public.inbox where business_id = l.business_id
        and received_at > now() - interval '1 day') >= 200 then
    raise exception 'too many files today';
  end if;
  insert into public.inbox(business_id, link_id, filename, content)
    values (l.business_id, l.id, left(filename, 200), decode(content_b64, 'base64'));
  update public.sync_links set last_used = now() where id = l.id;
  select name into bname from public.businesses where id = l.business_id;
  return bname;
end $$;

grant select, insert, update, delete on public.sync_links, public.inbox to authenticated;
revoke all on public.sync_links, public.inbox from anon;
revoke execute on function public.create_sync_code(uuid, text) from public, anon;
grant execute on function public.create_sync_code(uuid, text) to authenticated;
-- The extension isn't signed in, so these two must work for anyone holding a valid code.
grant execute on function public.sync_whoami(text), public.sync_push(text, text, text) to anon, authenticated;
