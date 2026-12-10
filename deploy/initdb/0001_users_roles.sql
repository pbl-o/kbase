-- @22 CA3 esquema inicial; Postgres lo corre solo con el volumen pgdata vacío (make db-reset lo recrea)
create table roles (
  name text primary key
);
create table users (
  id uuid primary key,
  email text not null unique,
  password_hash text not null,
  created_at timestamptz not null default now(),
  disabled_at timestamptz null
);
create table user_roles (
  user_id uuid not null references users(id) on delete cascade,
  role text not null references roles(name),
  primary key (user_id, role)
);
insert into roles (name) values ('admin'), ('user');
