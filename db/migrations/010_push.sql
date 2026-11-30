create table if not exists push_subs (
  endpoint   text primary key,
  user_id    uuid not null,
  p256dh     text not null,
  auth       text not null,
  created_at timestamptz not null default now()
);
create index if not exists push_subs_user on push_subs (user_id);
create table if not exists push_keys (id int primary key default 1 check (id = 1), public_key text not null, private_key text not null);
create table if not exists app_config (key text primary key, value text not null);
