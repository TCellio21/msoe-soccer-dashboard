CREATE TABLE matches(match_id text PRIMARY KEY, opponent text, venue text, gf int, ga int, season int, win int, recent_win double precision, recent_gf double precision, recent_ga double precision);
COPY matches FROM '/seed/features.csv' WITH (FORMAT csv, HEADER true);
CREATE TABLE usage(route text, status int, calls bigint DEFAULT 1, PRIMARY KEY(route,status));
