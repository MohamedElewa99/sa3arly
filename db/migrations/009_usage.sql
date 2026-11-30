create table if not exists visits (
  sid        uuid primary key,                      -- one opening of the app or the site
  device     uuid not null,                         -- a random id the browser keeps, so a returning visitor is known
  user_id    uuid,                                  -- set when the visitor is signed in
  started    timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  screens    int not null default 1,
  pwa        boolean not null default false,        -- opened as the installed app
  mobile     boolean not null default false
);
create index if not exists visits_started on visits (started desc);
create index if not exists visits_device on visits (device, started desc);
create table if not exists seen_users (              -- the email of every account that used the app, for the admin page
  user_id    uuid primary key,
  email      text,
  first_seen timestamptz not null default now(),
  last_seen  timestamptz not null default now()
);
create table if not exists admins (user_id uuid primary key);   -- filled only by the owner's lockdown job
