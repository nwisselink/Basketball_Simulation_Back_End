-- Careers, uploaded lab data and uploaded names. Applied by basketball_sim/storage/postgres.py when the server starts.
-- Never change a file that has been applied somewhere: add another one.
--
-- Everything is in a schema of its own, which Supabase's Data API doesn't serve, and row level security without policies keeps
-- everybody out but the owner of the tables. A career is a pickle, and loading one can run code: whoever can write to
-- career_saves can run code on the server.

create schema if not exists sim;
revoke all on schema sim from public;

create table sim.careers (
    id bigint generated always as identity primary key,
    owner_id uuid not null,
    slug text not null,
    created_at timestamptz not null default now(),
    unique (owner_id, slug)
);

-- The whole career. A save only counts if nobody else saved since it was read: see revision in postgres.py
create table sim.career_saves (
    career_id bigint primary key references sim.careers on delete cascade,
    revision bigint not null,
    saved_at timestamptz not null default now(),
    data bytea not null
);

-- What a season starts with and leaves behind, as compressed JSON
create table sim.season_documents (
    career_id bigint not null references sim.careers on delete cascade,
    season text not null,
    kind text not null,
    data bytea not null,
    primary key (career_id, season, kind)
);

-- Every game of the league, see basketball_sim/analytics/game_format.py
create table sim.league_games (
    career_id bigint not null references sim.careers on delete cascade,
    season text not null,
    place integer not null,
    home text not null,
    away text not null,
    data bytea not null,
    paths bytea,
    primary key (career_id, season, place)
);

create table sim.league_seasons (
    career_id bigint not null references sim.careers on delete cascade,
    season text collate "C" not null,
    data bytea not null,
    primary key (career_id, season)
);

-- The stats tables, with the columns of basketball_sim/simulation/league/stats_export.py
create table sim.player_seasons (
    career_id bigint not null references sim.careers on delete cascade,
    season text collate "C" not null,
    player_id text, name text, team text, conference text, "class" text, position text, archetype text, ovr real, potential real, stars integer,
    transfer_from text, gp integer, min real, pts integer, fgm integer, fga integer, "3pm" integer, "3pa" integer, ftm integer, fta integer,
    oreb integer, dreb integer, reb integer, ast integer, stl integer, blk integer, tov integer, fouls integer, flagrant integer, mpg real,
    ppg real, rpg real, apg real, spg real, bpg real, tpg real, fg_pct real, "3p_pct" real, ft_pct real, efg_pct real, ts_pct real,
    primary key (career_id, season, player_id)
);

create table sim.team_seasons (
    career_id bigint not null references sim.careers on delete cascade,
    season text collate "C" not null,
    team text, name text, conference text, prestige real, w integer, l integer, win_pct real, conf_w integer, conf_l integer, pf integer,
    pa integer, ppg real, opp_ppg real, margin real, srs real, srs_rank integer, results real, victory real, power real, sos real, pace real,
    off_rtg real, def_rtg real, net_rtg real, reg_season_champ integer, conf_tourney_champ integer, ncaa_seed integer, ncaa_region text,
    ncaa_result text, national_champ integer, gp integer, min real, pts integer, fgm integer, fga integer, "3pm" integer, "3pa" integer,
    ftm integer, fta integer, oreb integer, dreb integer, reb integer, ast integer, stl integer, blk integer, tov integer, fouls integer,
    flagrant integer, opp_pts integer, opp_fgm integer, opp_fga integer, opp_3pm integer, opp_3pa integer, opp_ftm integer, opp_fta integer,
    opp_oreb integer, opp_dreb integer, opp_reb integer, opp_ast integer, opp_stl integer, opp_blk integer, opp_tov integer, opp_fouls integer,
    opp_flagrant integer, fg_pct real, "3p_pct" real, ft_pct real, opp_fg_pct real, opp_3p_pct real, tov_rate real, oreb_rate real,
    primary key (career_id, season, team)
);

create table sim.games (
    career_id bigint not null references sim.careers on delete cascade,
    season text collate "C" not null,
    game_id text, date text, type text, conference text, round text, region text, home text, away text, neutral_site integer, home_score integer,
    away_score integer, overtimes integer, possessions real, winner text,
    primary key (career_id, season, game_id)
);

create table sim.awards (
    career_id bigint not null references sim.careers on delete cascade,
    season text collate "C" not null,
    place integer not null,
    scope text, award text, player_id text, name text, team text, conference text, "class" text, position text, ppg real, rpg real, apg real,
    spg real, bpg real, record text,
    primary key (career_id, season, place)
);

-- The Analytics Lab's uploads. json and not jsonb: the order of the columns is part of it
create table sim.lab_datasets (
    id bigint generated always as identity primary key,
    owner_id uuid not null,
    slug text not null,
    revision bigint not null default 1,
    info json not null,
    unique (owner_id, slug)
);

create table sim.lab_files (
    dataset_id bigint not null references sim.lab_datasets on delete cascade,
    file_id text not null,
    data bytea not null,
    primary key (dataset_id, file_id)
);

create table sim.league_names (
    owner_id uuid not null,
    key text not null,
    data json not null,
    primary key (owner_id, key)
);

-- These are compressed already
alter table sim.career_saves alter column data set storage external;
alter table sim.season_documents alter column data set storage external;
alter table sim.league_games alter column data set storage external, alter column paths set storage external;
alter table sim.league_seasons alter column data set storage external;
alter table sim.lab_files alter column data set storage external;

-- A save replaces megabytes, so clean up after every few of them and not after a share of the table
alter table sim.career_saves set (autovacuum_vacuum_scale_factor = 0, autovacuum_vacuum_threshold = 5,
    toast.autovacuum_vacuum_scale_factor = 0, toast.autovacuum_vacuum_threshold = 5000);

alter table sim.careers enable row level security;
alter table sim.career_saves enable row level security;
alter table sim.season_documents enable row level security;
alter table sim.league_games enable row level security;
alter table sim.league_seasons enable row level security;
alter table sim.player_seasons enable row level security;
alter table sim.team_seasons enable row level security;
alter table sim.games enable row level security;
alter table sim.awards enable row level security;
alter table sim.lab_datasets enable row level security;
alter table sim.lab_files enable row level security;
alter table sim.league_names enable row level security;
