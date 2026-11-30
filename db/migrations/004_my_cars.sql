-- عربياتي: the cars a trader has in stock. Private to each user (no one else ever sees them), written only by the
-- /api/garage function (server side, checks the Supabase Auth token): RLS on, no policies.
create table if not exists my_cars (
  id         bigserial primary key,
  user_id    uuid not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  make       text not null,
  model      text not null,
  year       int  not null,
  trim       text,
  km         int  not null,
  price      bigint,
  status     text not null default 'available' check (status in ('available', 'reserved', 'sold')),
  notes      text,
  details    jsonb not null default '{}'::jsonb,
  cover      text,
  photos     jsonb not null default '[]'::jsonb
);
create index if not exists my_cars_user on my_cars (user_id, updated_at desc);
alter table my_cars enable row level security;
-- the showroom's team: the owner (user_id of the cars) adds people by email; they see and change the cars,
-- never what the owner paid for them. Who added and who last changed each car is kept.
alter table my_cars add column if not exists cost bigint;          -- what the owner paid
alter table my_cars add column if not exists expenses bigint;      -- what he spent on it since (repairs, papers, transport)
alter table my_cars add column if not exists added_by uuid;
alter table my_cars add column if not exists edited_by uuid;
create table if not exists team_members (
  owner_id   uuid not null,
  email      text not null,
  member_id  uuid,                      -- filled the first time that person signs in
  added_at   timestamptz not null default now(),
  primary key (owner_id, email)
);
create unique index if not exists team_members_member on team_members (member_id) where member_id is not null;
-- the month's accounts: when a car was sold and for how much; a deleted car keeps its row (hidden) so a sale stays counted
alter table my_cars add column if not exists sold_at timestamptz;
alter table my_cars add column if not exists sold_price bigint;
alter table my_cars add column if not exists deleted_at timestamptz;
alter table team_members enable row level security;
