-- PokeIdle Manager: login por IP e área da Kami no Supabase.
--
-- Como usar (uma vez só): abra o SQL Editor do projeto, cole este arquivo inteiro e clique em Run.
-- Depois, numa consulta nova, crie a senha da Kami (12 caracteres ou mais):
--     select public.pim_kami_set('escreva-aqui-a-senha');
-- Rodar este arquivo de novo não apaga ninguém.
--
-- A chave que vai dentro do app é pública: quem tiver o instalador consegue lê-la. Por isso ela não
-- enxerga nenhuma tabela. O app só chama as funções do fim, e toda senha é conferida aqui no banco.

create extension if not exists pgcrypto with schema extensions;

-- ---------------------------------------------------------------- tabelas
create table if not exists public.ip_users (
    ip            text primary key,
    password_hash text not null default '',          -- vazio = senha limpa pela Kami
    role          text not null default 'user' check (role in ('user', 'admin')),
    created_at    timestamptz not null default now(),
    last_login    timestamptz,
    pass_version  integer not null default 1         -- muda quando a senha muda: derruba quem estava dentro
);

create table if not exists public.pim_kami (
    id            integer primary key default 1 check (id = 1),
    password_hash text not null
);

create table if not exists public.pim_kami_sessions (
    token_hash text primary key,
    expires_at timestamptz not null
);

create table if not exists public.pim_attempts (
    id bigint generated always as identity primary key,
    ip text not null,
    at timestamptz not null default now()
);

alter table public.ip_users enable row level security;
alter table public.pim_kami enable row level security;
alter table public.pim_kami_sessions enable row level security;
alter table public.pim_attempts enable row level security;

revoke all on public.ip_users from public, anon, authenticated;
revoke all on public.pim_kami from public, anon, authenticated;
revoke all on public.pim_kami_sessions from public, anon, authenticated;
revoke all on public.pim_attempts from public, anon, authenticated;

-- ---------------------------------------------------------------- ajuda interna
-- O IP de quem chamou, lido dos cabeçalhos do próprio pedido: o app não tem como dizer outro.
-- Em IPv6 vale o bloco /64 (o computador troca o resto do endereço sozinho).
create or replace function public.pim_ip() returns text
language plpgsql stable set search_path = '' as $$
declare
    h json := coalesce(nullif(current_setting('request.headers', true), ''), '{}')::json;
    v text := coalesce(h ->> 'cf-connecting-ip', trim(split_part(h ->> 'x-forwarded-for', ',', 1)));
    a inet;
begin
    if v is null or v = '' then
        return null;
    end if;
    a := v::inet;
    if family(a) = 6 then
        return host(network(set_masklen(a, 64))) || '/64';
    end if;
    return host(a);
exception when others then
    return null;
end $$;
revoke execute on function public.pim_ip() from public, anon, authenticated;

-- 5 senhas erradas em 1 minuto bloqueiam o IP por um tempo.
create or replace function public.pim_blocked() returns boolean
language sql stable set search_path = '' as $$
    select count(*) >= 5 from public.pim_attempts
    where ip = coalesce(public.pim_ip(), '?') and at > now() - interval '1 minute';
$$;
revoke execute on function public.pim_blocked() from public, anon, authenticated;

create or replace function public.pim_fail() returns void
language sql set search_path = '' as $$
    insert into public.pim_attempts (ip) values (coalesce(public.pim_ip(), '?'));
    delete from public.pim_attempts where at < now() - interval '1 day';
$$;
revoke execute on function public.pim_fail() from public, anon, authenticated;

create or replace function public.pim_is_kami(p_token text) returns boolean
language sql stable set search_path = '' as $$
    select exists (
        select 1 from public.pim_kami_sessions
        where token_hash = encode(extensions.digest(coalesce(p_token, ''), 'sha256'), 'hex') and expires_at > now());
$$;
revoke execute on function public.pim_is_kami(text) from public, anon, authenticated;

-- Só pelo SQL Editor: cria ou troca a senha da Kami.
create or replace function public.pim_kami_set(p_password text) returns text
language plpgsql security definer set search_path = '' as $$
begin
    if length(coalesce(p_password, '')) < 12 then
        raise exception 'A senha da Kami precisa ter pelo menos 12 caracteres.';
    end if;
    insert into public.pim_kami (id, password_hash)
    values (1, extensions.crypt(p_password, extensions.gen_salt('bf', 10)))
    on conflict (id) do update set password_hash = excluded.password_hash;
    delete from public.pim_kami_sessions where true;
    return 'Senha da Kami gravada.';
end $$;
revoke execute on function public.pim_kami_set(text) from public, anon, authenticated;

-- ---------------------------------------------------------------- o que o app pode chamar
create or replace function public.pim_me() returns json
language plpgsql security definer set search_path = '' as $$
declare
    v_ip text := public.pim_ip();
    u public.ip_users%rowtype;
begin
    if v_ip is null then
        return json_build_object('ok', false, 'code', 'no_ip');
    end if;
    select * into u from public.ip_users where ip = v_ip;
    return json_build_object('ok', true, 'ip', v_ip, 'registered', u.ip is not null,
        'hasPassword', coalesce(u.password_hash, '') <> '', 'passVersion', coalesce(u.pass_version, 0),
        'kamiSet', exists (select 1 from public.pim_kami));
end $$;
revoke execute on function public.pim_me() from public, anon, authenticated;
grant execute on function public.pim_me() to anon;

create or replace function public.pim_register(p_password text) returns json
language plpgsql security definer set search_path = '' as $$
declare
    v_ip text := public.pim_ip();
    v_version integer;
begin
    if v_ip is null then
        return json_build_object('ok', false, 'code', 'no_ip');
    end if;
    if length(coalesce(p_password, '')) < 8 then
        return json_build_object('ok', false, 'code', 'short');
    end if;
    insert into public.ip_users as u (ip, password_hash, last_login)
    values (v_ip, extensions.crypt(p_password, extensions.gen_salt('bf', 10)), now())
    on conflict (ip) do update
        set password_hash = excluded.password_hash, pass_version = u.pass_version + 1, last_login = now()
        where u.password_hash = ''                   -- quem já tem senha só muda pela Kami
    returning u.pass_version into v_version;
    if v_version is null then
        return json_build_object('ok', false, 'code', 'exists');
    end if;
    return json_build_object('ok', true, 'ip', v_ip, 'passVersion', v_version);
end $$;
revoke execute on function public.pim_register(text) from public, anon, authenticated;
grant execute on function public.pim_register(text) to anon;

create or replace function public.pim_login(p_password text) returns json
language plpgsql security definer set search_path = '' as $$
declare
    v_ip text := public.pim_ip();
    u public.ip_users%rowtype;
begin
    if public.pim_blocked() then
        return json_build_object('ok', false, 'code', 'rate');
    end if;
    select * into u from public.ip_users where ip = v_ip;
    if u.ip is null then
        return json_build_object('ok', false, 'code', 'unknown');
    end if;
    if u.password_hash = '' then
        return json_build_object('ok', false, 'code', 'cleared');
    end if;
    if extensions.crypt(coalesce(p_password, ''), u.password_hash) <> u.password_hash then
        perform public.pim_fail();
        return json_build_object('ok', false, 'code', 'wrong');
    end if;
    update public.ip_users set last_login = now() where ip = v_ip;
    return json_build_object('ok', true, 'ip', v_ip, 'passVersion', u.pass_version);
end $$;
revoke execute on function public.pim_login(text) from public, anon, authenticated;
grant execute on function public.pim_login(text) to anon;

create or replace function public.pim_kami_login(p_password text) returns json
language plpgsql security definer set search_path = '' as $$
declare
    v_hash text;
    v_token text;
begin
    if public.pim_blocked() then
        return json_build_object('ok', false, 'code', 'rate');
    end if;
    select password_hash into v_hash from public.pim_kami where id = 1;
    if v_hash is null then
        return json_build_object('ok', false, 'code', 'unset');
    end if;
    if extensions.crypt(coalesce(p_password, ''), v_hash) <> v_hash then
        perform public.pim_fail();
        return json_build_object('ok', false, 'code', 'wrong');
    end if;
    v_token := encode(extensions.gen_random_bytes(32), 'hex');
    delete from public.pim_kami_sessions where expires_at < now();
    insert into public.pim_kami_sessions (token_hash, expires_at)
    values (encode(extensions.digest(v_token, 'sha256'), 'hex'), now() + interval '12 hours');
    return json_build_object('ok', true, 'token', v_token);
end $$;
revoke execute on function public.pim_kami_login(text) from public, anon, authenticated;
grant execute on function public.pim_kami_login(text) to anon;

create or replace function public.pim_kami_users(p_token text) returns json
language plpgsql security definer set search_path = '' as $$
begin
    if not public.pim_is_kami(p_token) then
        return json_build_object('ok', false, 'code', 'denied');
    end if;
    return json_build_object('ok', true, 'users', coalesce((
        select json_agg(json_build_object('ip', ip, 'role', role, 'hasPassword', password_hash <> '',
            'createdAt', extract(epoch from created_at), 'lastLogin', extract(epoch from last_login))
            order by created_at, ip)
        from public.ip_users), '[]'::json));
end $$;
revoke execute on function public.pim_kami_users(text) from public, anon, authenticated;
grant execute on function public.pim_kami_users(text) to anon;

-- "Resetar senha": com p_password define a nova; sem ela, limpa para a pessoa criar outra.
create or replace function public.pim_kami_reset(p_token text, p_ip text, p_password text default null) returns json
language plpgsql security definer set search_path = '' as $$
begin
    if not public.pim_is_kami(p_token) then
        return json_build_object('ok', false, 'code', 'denied');
    end if;
    if p_password is not null and length(p_password) < 8 then
        return json_build_object('ok', false, 'code', 'short');
    end if;
    update public.ip_users
        set password_hash = case when p_password is null then ''
                                 else extensions.crypt(p_password, extensions.gen_salt('bf', 10)) end,
            pass_version = pass_version + 1
        where ip = p_ip;
    if not found then
        return json_build_object('ok', false, 'code', 'unknown');
    end if;
    delete from public.pim_attempts where ip = p_ip;
    return json_build_object('ok', true);
end $$;
revoke execute on function public.pim_kami_reset(text, text, text) from public, anon, authenticated;
grant execute on function public.pim_kami_reset(text, text, text) to anon;

create or replace function public.pim_kami_logout(p_token text) returns json
language plpgsql security definer set search_path = '' as $$
begin
    delete from public.pim_kami_sessions
    where token_hash = encode(extensions.digest(coalesce(p_token, ''), 'sha256'), 'hex');
    return json_build_object('ok', true);
end $$;
revoke execute on function public.pim_kami_logout(text) from public, anon, authenticated;
grant execute on function public.pim_kami_logout(text) to anon;

notify pgrst, 'reload schema';
