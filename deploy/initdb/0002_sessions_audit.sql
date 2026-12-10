-- @24 CA1 sesiones y auditoría; Postgres lo corre solo con volumen vacío (make db-reset)
create table sessions (
  id_hash text primary key,
  user_id uuid not null references users(id) on delete cascade,
  created_at timestamptz not null,
  expires_at timestamptz not null,
  absolute_expires_at timestamptz not null,
  revoked_at timestamptz null,
  last_seen_at timestamptz not null
);
create index sessions_user_id_idx on sessions (user_id);
create table audit_events (
  id bigserial primary key,
  at timestamptz not null default now(),
  actor_id uuid null references users(id) on delete set null,
  event text not null,
  target text null,
  ip_hash text null
);
