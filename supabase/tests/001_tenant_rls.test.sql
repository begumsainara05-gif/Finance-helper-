begin;

select plan(8);

-- Isolated synthetic identities and rows for this database test transaction.
insert into auth.users (
    id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at
) values
(
    '10000000-0000-4000-8000-000000000001',
    'authenticated', 'authenticated', 'tenant-a@example.invalid', '',
    now(), '{}'::jsonb, '{}'::jsonb, now(), now()
),
(
    '20000000-0000-4000-8000-000000000002',
    'authenticated', 'authenticated', 'tenant-b@example.invalid', '',
    now(), '{}'::jsonb, '{}'::jsonb, now(), now()
);

insert into public.organizations (id, name) values
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'Synthetic Practice A'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'Synthetic Practice B');

insert into public.organization_memberships (organization_id, user_id, role, status) values
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000001', 'owner', 'active'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', '20000000-0000-4000-8000-000000000002', 'owner', 'active');

insert into public.clients (id, organization_id, name) values
    ('aaaaaaaa-0000-4000-8000-000000000001', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'Synthetic Client A'),
    ('bbbbbbbb-0000-4000-8000-000000000002', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'Synthetic Client B');

set local role authenticated;
select set_config('request.jwt.claim.sub', '10000000-0000-4000-8000-000000000001', true);
select set_config('request.jwt.claim.role', 'authenticated', true);

select is((select count(*)::int from public.organizations), 1, 'User A sees only its organization');
select is((select count(*)::int from public.organization_memberships), 1, 'User A sees only its own membership');
select is((select count(*)::int from public.clients), 1, 'User A sees only its organization clients');
select is((select count(*)::int from public.clients where id = 'bbbbbbbb-0000-4000-8000-000000000002'), 0, 'User A cannot infer User B client by ID');

select set_config('request.jwt.claim.sub', '20000000-0000-4000-8000-000000000002', true);
select is((select count(*)::int from public.organizations), 1, 'User B sees only its organization');
select is((select count(*)::int from public.clients), 1, 'User B sees only its organization clients');

select is(has_table_privilege('authenticated', 'public.clients', 'INSERT'), false, 'Browser role cannot insert client rows');
select is(has_table_privilege('authenticated', 'public.clients', 'DELETE'), false, 'Browser role cannot delete client rows');

reset role;
select * from finish();
rollback;
