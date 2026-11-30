-- Execute uma vez no Supabase: SQL Editor > New query > Run.
create extension if not exists pgcrypto;

create table if not exists public.study_days (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  study_date date not null,
  notes text not null default '',
  reminders jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now(),
  unique (user_id, study_date)
);

create table if not exists public.study_activities (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  study_date date not null,
  title text not null check (char_length(title) between 1 and 70),
  category text not null default 'study' check (category in ('study','exercise','other')),
  target_minutes integer check (target_minutes is null or target_minutes between 1 and 600),
  elapsed_ms bigint not null default 0 check (elapsed_ms >= 0),
  started_at timestamptz,
  completed boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.study_days enable row level security;
alter table public.study_activities enable row level security;

drop policy if exists "Users manage own study days" on public.study_days;
create policy "Users manage own study days" on public.study_days
  for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "Users manage own study activities" on public.study_activities;
create policy "Users manage own study activities" on public.study_activities
  for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);

create index if not exists study_activities_user_date_idx on public.study_activities(user_id, study_date);
create index if not exists study_days_user_date_idx on public.study_days(user_id, study_date);

-- Permissões necessárias para o app; as políticas RLS acima limitam cada usuário aos próprios registros.
grant usage on schema public to authenticated;
grant select, insert, update, delete on public.study_days to authenticated;
grant select, insert, update, delete on public.study_activities to authenticated;
