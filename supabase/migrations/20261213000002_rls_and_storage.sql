-- Row-level security. The FastAPI backend connects with a privileged role and enforces
-- ownership in code; these policies are defense-in-depth for any direct client access
-- (e.g. supabase-js with the anon key + user JWT). Users may only READ their own rows
-- directly; all writes go through the API (which validates state transitions and costs).

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.profiles where id = auth.uid() and role = 'admin');
$$;

do $$
declare t text;
begin
  foreach t in array array['books','book_chapters','story_analyses','characters','character_references',
                           'movies','screenplays','scenes','storyboards','generation_jobs','generated_assets',
                           'movie_renders','usage_records','credit_transactions']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format($p$create policy %I on public.%I for select using (user_id = auth.uid() or public.is_admin())$p$,
                   t || '_owner_select', t);
  end loop;
end $$;

alter table public.profiles enable row level security;
create policy profiles_self_select on public.profiles for select using (id = auth.uid() or public.is_admin());
-- users may change their display name only; role/credits are protected by the column grant below
create policy profiles_self_update on public.profiles for update using (id = auth.uid()) with check (id = auth.uid());
revoke update on public.profiles from authenticated, anon;
grant update (display_name) on public.profiles to authenticated;

-- copyright reports: anyone may file one (insert), only admins may read them
alter table public.copyright_reports enable row level security;
create policy copyright_reports_insert on public.copyright_reports for insert with check (true);
create policy copyright_reports_admin_select on public.copyright_reports for select using (public.is_admin());

-- ---------------------------------------------------------------------------
-- Storage: one private bucket. Object keys are always "<user_id>/..." so the
-- first path segment identifies the owner. Downloads use signed URLs minted by the API.
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit)
values ('book2cinema', 'book2cinema', false, 524288000)
on conflict (id) do update set public = false;

create policy "owner can read own objects" on storage.objects for select
  using (bucket_id = 'book2cinema' and (storage.foldername(name))[1] = auth.uid()::text);
