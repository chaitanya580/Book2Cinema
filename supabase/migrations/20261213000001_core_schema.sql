-- Book2Cinema core schema
-- Target: Supabase Postgres (auth.users exists). All user data is owned via user_id -> profiles.id -> auth.users.id.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- helpers
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

-- ---------------------------------------------------------------------------
-- profiles
-- ---------------------------------------------------------------------------
create table public.profiles (
  id              uuid primary key references auth.users(id) on delete cascade,
  email           text not null,
  display_name    text,
  role            text not null default 'user' check (role in ('user','admin')),
  credits_balance integer not null default 0 check (credits_balance >= 0),  -- 1 credit = $0.01; welcome credits granted via credit_transactions
  is_disabled     boolean not null default false,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create unique index profiles_email_idx on public.profiles (lower(email));

-- create a profile row whenever a Supabase auth user signs up
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, email, display_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data->>'display_name', split_part(new.email,'@',1)))
  on conflict (id) do nothing;
  return new;
end $$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- books
-- ---------------------------------------------------------------------------
create table public.books (
  id                 uuid primary key default gen_random_uuid(),
  user_id            uuid not null references public.profiles(id) on delete cascade,
  title              text not null,
  author             text,
  original_filename  text not null,
  file_format        text not null check (file_format in ('pdf','epub','docx','txt')),
  file_size          bigint not null check (file_size > 0),
  sha256             text not null,
  storage_path       text not null,
  status             text not null default 'uploaded'
                     check (status in ('uploaded','extracting','extracted','analyzing','analyzed','failed','disabled')),
  word_count         integer not null default 0,
  rights_declaration jsonb not null,       -- {basis, statement, accepted_at, ip_hash}
  is_demo            boolean not null default false,
  error_message      text,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);
create index books_user_idx on public.books (user_id, created_at desc);
create index books_status_idx on public.books (status);

create table public.book_chapters (
  id          uuid primary key default gen_random_uuid(),
  book_id     uuid not null references public.books(id) on delete cascade,
  user_id     uuid not null references public.profiles(id) on delete cascade,
  chapter_index integer not null,
  title       text not null,
  content     text not null,
  word_count  integer not null default 0,
  summary     text,
  created_at  timestamptz not null default now(),
  unique (book_id, chapter_index)
);
create index book_chapters_book_idx on public.book_chapters (book_id, chapter_index);

-- ---------------------------------------------------------------------------
-- story analysis + characters
-- ---------------------------------------------------------------------------
create table public.story_analyses (
  id           uuid primary key default gen_random_uuid(),
  book_id      uuid not null references public.books(id) on delete cascade,
  user_id      uuid not null references public.profiles(id) on delete cascade,
  version      integer not null default 1,
  status       text not null default 'pending' check (status in ('pending','completed','approved','failed')),
  provider     text not null,
  is_simulated boolean not null default false,  -- true when produced by the non-AI heuristic analyzer
  data         jsonb not null default '{}'::jsonb,
  approved_at  timestamptz,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (book_id, version)
);
create index story_analyses_book_idx on public.story_analyses (book_id, version desc);

create table public.characters (
  id                    uuid primary key default gen_random_uuid(),
  book_id               uuid not null references public.books(id) on delete cascade,
  analysis_id           uuid references public.story_analyses(id) on delete set null,
  user_id               uuid not null references public.profiles(id) on delete cascade,
  name                  text not null,
  importance            text not null default 'supporting' check (importance in ('main','supporting','minor')),
  story_role            text,
  physical_appearance   text,
  age_appearance        text,
  facial_features       text,
  hairstyle             text,
  clothing              text,
  body_type             text,
  personality           text,
  voice_characteristics text,
  voice_id              text,
  relationships         jsonb not null default '[]'::jsonb,  -- [{character, relation}]
  approved              boolean not null default false,
  sort_order            integer not null default 0,
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);
create index characters_book_idx on public.characters (book_id, sort_order);

-- ---------------------------------------------------------------------------
-- movies, screenplays, scenes, storyboards
-- ---------------------------------------------------------------------------
create table public.movies (
  id                      uuid primary key default gen_random_uuid(),
  user_id                 uuid not null references public.profiles(id) on delete cascade,
  book_id                 uuid not null references public.books(id) on delete cascade,
  analysis_id             uuid references public.story_analyses(id) on delete set null,
  title                   text not null,
  description             text,
  status                  text not null default 'draft' check (status in
                          ('draft','screenplay','storyboard','ready','producing','rendering','completed','failed','cancelled')),
  settings                jsonb not null default '{}'::jsonb,
  estimated_cost_cents    integer,
  actual_cost_cents       integer not null default 0,
  production_confirmed_at timestamptz,
  demo_mode               boolean not null default false,
  visibility              text not null default 'private' check (visibility in ('private')),
  error_message           text,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);
create index movies_user_idx on public.movies (user_id, created_at desc);
create index movies_book_idx on public.movies (book_id);
create index movies_status_idx on public.movies (status);

create table public.screenplays (
  id          uuid primary key default gen_random_uuid(),
  movie_id    uuid not null references public.movies(id) on delete cascade,
  user_id     uuid not null references public.profiles(id) on delete cascade,
  version     integer not null default 1,
  status      text not null default 'generated' check (status in ('generated','approved','superseded')),
  provider    text not null,
  is_simulated boolean not null default false,
  data        jsonb not null default '{}'::jsonb,   -- logline, synopsis, adaptation notes
  approved_at timestamptz,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  unique (movie_id, version)
);
create index screenplays_movie_idx on public.screenplays (movie_id, version desc);

create table public.scenes (
  id                 uuid primary key default gen_random_uuid(),
  movie_id           uuid not null references public.movies(id) on delete cascade,
  screenplay_id      uuid not null references public.screenplays(id) on delete cascade,
  user_id            uuid not null references public.profiles(id) on delete cascade,
  scene_number       integer not null,
  title              text not null,
  location           text not null,
  time_of_day        text not null,
  characters         jsonb not null default '[]'::jsonb,
  description        text not null,
  camera_direction   text,
  visual_description text,
  dialogue           jsonb not null default '[]'::jsonb,   -- [{character, line, direction}]
  narration          text,
  audio_instructions text,
  duration_sec       numeric(6,2) not null default 15,
  source_chapters    jsonb not null default '[]'::jsonb,
  continuity         jsonb not null default '{}'::jsonb,   -- {status, issues[]}
  status             text not null default 'draft' check (status in ('draft','approved','producing','produced','failed')),
  regeneration_count integer not null default 0,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (screenplay_id, scene_number)
);
create index scenes_movie_idx on public.scenes (movie_id, scene_number);

create table public.storyboards (
  id             uuid primary key default gen_random_uuid(),
  scene_id       uuid not null references public.scenes(id) on delete cascade,
  movie_id       uuid not null references public.movies(id) on delete cascade,
  user_id        uuid not null references public.profiles(id) on delete cascade,
  version        integer not null default 1,
  shots          jsonb not null default '[]'::jsonb,
  lighting       text,
  composition    text,
  image_asset_id uuid,
  status         text not null default 'generated' check (status in ('generated','approved','superseded')),
  approved_at    timestamptz,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (scene_id, version)
);
create index storyboards_movie_idx on public.storyboards (movie_id);

-- ---------------------------------------------------------------------------
-- jobs, assets, renders, usage
-- ---------------------------------------------------------------------------
create table public.generation_jobs (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  book_id         uuid references public.books(id) on delete cascade,
  movie_id        uuid references public.movies(id) on delete cascade,
  scene_id        uuid references public.scenes(id) on delete cascade,
  parent_job_id   uuid references public.generation_jobs(id) on delete cascade,
  job_type        text not null,
  stage           text not null,
  status          text not null default 'PENDING'
                  check (status in ('PENDING','PROCESSING','COMPLETED','FAILED','CANCELLED')),
  progress        integer not null default 0 check (progress between 0 and 100),
  message         text,
  payload         jsonb not null default '{}'::jsonb,
  result          jsonb not null default '{}'::jsonb,
  error_message   text,
  retry_count     integer not null default 0,
  max_retries     integer not null default 3,
  idempotency_key text not null unique,
  run_after       timestamptz not null default now(),
  locked_by       text,
  locked_at       timestamptz,
  started_at      timestamptz,
  completed_at    timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index generation_jobs_claim_idx on public.generation_jobs (status, run_after) where status = 'PENDING';
create index generation_jobs_movie_idx on public.generation_jobs (movie_id, created_at);
create index generation_jobs_book_idx on public.generation_jobs (book_id, created_at);
create index generation_jobs_user_idx on public.generation_jobs (user_id, created_at desc);
create index generation_jobs_parent_idx on public.generation_jobs (parent_job_id);

create table public.generated_assets (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  movie_id        uuid references public.movies(id) on delete cascade,
  scene_id        uuid references public.scenes(id) on delete cascade,
  character_id    uuid references public.characters(id) on delete cascade,
  job_id          uuid references public.generation_jobs(id) on delete set null,
  asset_type      text not null check (asset_type in
                  ('character_image','storyboard_image','scene_image','video_clip','voice','music','sfx',
                   'subtitle','poster','thumbnail','final_video')),
  storage_path    text not null,
  mime_type       text not null,
  size_bytes      bigint not null default 0,
  duration_sec    numeric(8,2),
  provider        text not null,
  model           text,
  is_simulated    boolean not null default false,
  prompt          text,
  metadata        jsonb not null default '{}'::jsonb,
  idempotency_key text unique,
  created_at      timestamptz not null default now()
);
create index generated_assets_scene_idx on public.generated_assets (scene_id, asset_type);
create index generated_assets_movie_idx on public.generated_assets (movie_id, asset_type);
create index generated_assets_character_idx on public.generated_assets (character_id);

alter table public.storyboards
  add constraint storyboards_image_asset_fk foreign key (image_asset_id)
  references public.generated_assets(id) on delete set null;

create table public.character_references (
  id           uuid primary key default gen_random_uuid(),
  character_id uuid not null references public.characters(id) on delete cascade,
  user_id      uuid not null references public.profiles(id) on delete cascade,
  asset_id     uuid not null references public.generated_assets(id) on delete cascade,
  prompt       text not null,
  is_primary   boolean not null default false,
  approved     boolean not null default false,
  created_at   timestamptz not null default now()
);
create index character_references_char_idx on public.character_references (character_id, created_at desc);

create table public.movie_renders (
  id             uuid primary key default gen_random_uuid(),
  movie_id       uuid not null references public.movies(id) on delete cascade,
  user_id        uuid not null references public.profiles(id) on delete cascade,
  job_id         uuid references public.generation_jobs(id) on delete set null,
  status         text not null default 'pending' check (status in ('pending','rendering','verified','failed')),
  video_path     text,
  subtitle_path  text,
  poster_path    text,
  thumbnail_path text,
  duration_sec   numeric(8,2),
  width          integer,
  height         integer,
  size_bytes     bigint,
  sha256         text,
  probe          jsonb not null default '{}'::jsonb,
  includes_simulated boolean not null default false,
  error_message  text,
  verified_at    timestamptz,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index movie_renders_movie_idx on public.movie_renders (movie_id, created_at desc);

create table public.usage_records (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  movie_id        uuid references public.movies(id) on delete set null,
  job_id          uuid references public.generation_jobs(id) on delete set null,
  provider        text not null,
  operation       text not null,
  model           text,
  units           numeric(12,3) not null default 0,
  unit_type       text not null,          -- tokens | images | seconds | characters
  cost_cents      integer not null default 0,
  latency_ms      integer,
  success         boolean not null default true,
  is_simulated    boolean not null default false,
  idempotency_key text unique,
  created_at      timestamptz not null default now()
);
create index usage_records_user_idx on public.usage_records (user_id, created_at desc);
create index usage_records_movie_idx on public.usage_records (movie_id);
create index usage_records_provider_idx on public.usage_records (provider, created_at desc);

create table public.credit_transactions (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references public.profiles(id) on delete cascade,
  movie_id        uuid references public.movies(id) on delete set null,
  amount          integer not null,       -- negative = debit/hold, positive = grant/refund
  kind            text not null check (kind in ('grant','hold','refund','adjustment')),
  description     text,
  idempotency_key text not null unique,
  created_at      timestamptz not null default now()
);
create index credit_transactions_user_idx on public.credit_transactions (user_id, created_at desc);

create table public.copyright_reports (
  id                uuid primary key default gen_random_uuid(),
  reporter_name     text not null,
  reporter_email    text not null,
  work_title        text not null,
  content_reference text not null,
  description       text not null,
  sworn_statement   boolean not null,
  status            text not null default 'open' check (status in ('open','reviewing','actioned','rejected')),
  resolution_notes  text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

-- updated_at triggers
do $$
declare t text;
begin
  foreach t in array array['profiles','books','story_analyses','characters','movies','screenplays','scenes',
                           'storyboards','generation_jobs','movie_renders','copyright_reports']
  loop
    execute format('create trigger %I_updated_at before update on public.%I for each row execute function public.set_updated_at()', t, t);
  end loop;
end $$;
