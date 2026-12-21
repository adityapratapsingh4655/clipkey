-- ClipKey Initial Schema (Supabase Postgres + RLS + Private Storage)
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

create table if not exists private.login_attempts (
  id bigint generated always as identity primary key,
  identifier_hash text not null,
  ip_hash text not null,
  failed_count integer not null default 0,
  locked_until timestamptz,
  last_attempt_at timestamptz not null default now(),
  unique (identifier_hash, ip_hash)
);

create table if not exists private.auth_identities (
  user_id uuid primary key references auth.users(id) on delete cascade,
  username text not null,
  username_normalized text generated always as (lower(trim(username))) stored unique,
  auth_email text not null unique,
  has_recovery_email boolean not null default false,
  created_at timestamptz not null default now(),
  constraint auth_identities_username_format check (username ~ '^[a-zA-Z0-9_]{3,24}$')
);

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text not null unique,
  display_name text,
  trigger_prefix text not null default '',
  auto_suggest_enabled boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint profiles_username_format check (username ~ '^[a-zA-Z0-9_]{3,24}$')
);

create table if not exists public.security_events (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  event_type text not null check (event_type in (
    'signup', 'login_success', 'login_failed', 'logout',
    'password_changed', 'mfa_enabled', 'mfa_disabled',
    'device_paired', 'device_revoked', 'sessions_revoked'
  )),
  ip_masked text,
  user_agent text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists security_events_user_id_idx on public.security_events (user_id, created_at desc);

create table if not exists public.clips (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  media_type text not null check (media_type in ('video', 'image', 'gif', 'text')),
  storage_path text,
  thumbnail_path text,
  text_content text,
  mime_type text,
  duration_ms integer,
  has_audio boolean not null default false,
  source_platform text check (source_platform in ('upload', 'youtube', 'instagram', 'text')),
  source_url text,
  trim_start_ms integer,
  trim_end_ms integer,
  file_size_bytes bigint,
  use_count bigint not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint clips_max_10s_check check (
    (duration_ms is null or (duration_ms > 0 and duration_ms <= 10000))
    and (
      trim_start_ms is null or trim_end_ms is null
      or (trim_start_ms >= 0 and trim_end_ms > trim_start_ms and (trim_end_ms - trim_start_ms) <= 10000)
    )
  )
);
create index if not exists clips_user_id_idx on public.clips (user_id, created_at desc);

create table if not exists public.clip_keywords (
  id bigint generated always as identity primary key,
  clip_id uuid not null references public.clips(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  keyword text not null,
  keyword_normalized text generated always as (lower(trim(keyword))) stored,
  created_at timestamptz not null default now(),
  unique (user_id, keyword_normalized, clip_id)
);
create index if not exists clip_keywords_clip_id_idx on public.clip_keywords (clip_id);
create index if not exists clip_keywords_prefix_idx on public.clip_keywords (user_id, keyword_normalized text_pattern_ops);

create table if not exists public.device_links (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  device_name text not null,
  platform text not null check (platform in ('windows', 'android')),
  token_hash text not null unique,
  last_seen_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists device_links_user_id_idx on public.device_links (user_id);

alter table public.profiles enable row level security;
alter table public.profiles force row level security;
create policy "profiles_select_own" on public.profiles for select to authenticated using ((select auth.uid()) = id);
create policy "profiles_insert_own" on public.profiles for insert to authenticated with check ((select auth.uid()) = id);
create policy "profiles_update_own" on public.profiles for update to authenticated using ((select auth.uid()) = id) with check ((select auth.uid()) = id);

alter table public.security_events enable row level security;
alter table public.security_events force row level security;
create policy "security_events_select_own" on public.security_events for select to authenticated using ((select auth.uid()) = user_id);
create policy "security_events_insert_own" on public.security_events for insert to authenticated with check ((select auth.uid()) = user_id);

alter table public.clips enable row level security;
alter table public.clips force row level security;
create policy "clips_select_own" on public.clips for select to authenticated using ((select auth.uid()) = user_id);
create policy "clips_insert_own" on public.clips for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "clips_update_own" on public.clips for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "clips_delete_own" on public.clips for delete to authenticated using ((select auth.uid()) = user_id);

alter table public.clip_keywords enable row level security;
alter table public.clip_keywords force row level security;
create policy "clip_keywords_select_own" on public.clip_keywords for select to authenticated using ((select auth.uid()) = user_id);
create policy "clip_keywords_insert_own" on public.clip_keywords for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "clip_keywords_update_own" on public.clip_keywords for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "clip_keywords_delete_own" on public.clip_keywords for delete to authenticated using ((select auth.uid()) = user_id);

alter table public.device_links enable row level security;
alter table public.device_links force row level security;
create policy "device_links_select_own" on public.device_links for select to authenticated using ((select auth.uid()) = user_id);
create policy "device_links_insert_own" on public.device_links for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "device_links_update_own" on public.device_links for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "device_links_delete_own" on public.device_links for delete to authenticated using ((select auth.uid()) = user_id);

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'clip-media',
  'clip-media',
  false,
  26214400,
  array['video/mp4', 'video/webm', 'image/png', 'image/jpeg', 'image/gif', 'image/webp']
)
on conflict (id) do nothing;

create policy "clip_media_select_own" on storage.objects
  for select to authenticated
  using (bucket_id = 'clip-media' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "clip_media_insert_own" on storage.objects
  for insert to authenticated
  with check (bucket_id = 'clip-media' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "clip_media_update_own" on storage.objects
  for update to authenticated
  using (bucket_id = 'clip-media' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'clip-media' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "clip_media_delete_own" on storage.objects
  for delete to authenticated
  using (bucket_id = 'clip-media' and (storage.foldername(name))[1] = (select auth.uid())::text);
