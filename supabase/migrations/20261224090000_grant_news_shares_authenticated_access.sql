-- Restore authenticated access to users' own news share history.
-- Row-level security policies already restrict reads and inserts to auth.uid() = user_id.
grant select, insert on table public.news_shares to authenticated;
