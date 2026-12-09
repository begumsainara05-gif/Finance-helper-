-- Development proof-of-concept only. No taxpayer or customer data.
-- Protected tables are read-only to browser-authenticated roles in this phase.
-- All writes will later pass through FastAPI after authorization and audit controls exist.

create schema if not exists private;

create table public.organizations (
    id uuid primary key default gen_random_uuid(),
    name text not null check (char_length(trim(name)) between 2 and 120),
    created_at timestamptz not null default now()
);

create table public.organization_memberships (
    organization_id uuid not null references public.organizations(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('owner', 'admin', 'reviewer', 'preparer', 'read_only')),
    status text not null default 'active' check (status in ('invited', 'active', 'suspended')),
    created_at timestamptz not null default now(),
    primary key (organization_id, user_id)
);

create index organization_memberships_user_id_idx
    on public.organization_memberships (user_id);

create table public.clients (
    id uuid primary key default gen_random_uuid(),
    organization_id uuid not null references public.organizations(id) on delete restrict,
    name text not null check (char_length(trim(name)) between 2 and 160),
    gstin text check (gstin is null or gstin ~ '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'),
    created_at timestamptz not null default now(),
    unique (organization_id, id),
    unique (organization_id, name)
);

-- The function is intentionally isolated from exposed API schemas. It reads only
-- membership rows and derives the user from Supabase's verified request JWT.
create or replace function private.is_active_org_member(p_organization_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1
        from public.organization_memberships as membership
        where membership.organization_id = p_organization_id
          and membership.user_id = (select auth.uid())
          and membership.status = 'active'
    );
$$;

revoke all on function private.is_active_org_member(uuid) from public, anon;
grant usage on schema private to authenticated;
grant execute on function private.is_active_org_member(uuid) to authenticated;

alter table public.organizations enable row level security;
alter table public.organization_memberships enable row level security;
alter table public.clients enable row level security;

-- No anonymous access. Authenticated users can read only their own active
-- membership rows, organizations they belong to, and clients in those orgs.
revoke all on public.organizations, public.organization_memberships, public.clients
    from anon, authenticated;
grant select on public.organizations, public.organization_memberships, public.clients
    to authenticated;

create policy "members can read their organizations"
    on public.organizations
    for select
    to authenticated
    using ((select private.is_active_org_member(id)));

create policy "users can read their own memberships"
    on public.organization_memberships
    for select
    to authenticated
    using (user_id = (select auth.uid()));

create policy "active members can read organization clients"
    on public.clients
    for select
    to authenticated
    using ((select private.is_active_org_member(organization_id)));

-- Deliberately no INSERT/UPDATE/DELETE policies or grants yet.
-- Membership provisioning and business writes must be server-authorized,
-- audited, and tested before they are enabled.
