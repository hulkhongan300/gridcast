-- All timestamps are Portugal local time, as published by E-REDES.
create table if not exists consumption (
    hour timestamp primary key,
    mwh  double precision not null
);

create table if not exists temperature (
    hour    timestamp primary key,
    celsius double precision not null
);

-- source: 'model' (live, made the day before), 'backtest' (out-of-sample history) or 'eredes' (official)
create table if not exists forecasts (
    source     text             not null,
    hour       timestamp        not null,
    mwh        double precision not null,
    created_at timestamptz      not null default now(),
    primary key (source, hour)
);

-- Plain-language summary of each day's live forecast, written by a local LLM.
create table if not exists summaries (
    day        date        primary key,
    text       text        not null,
    model      text        not null,
    created_at timestamptz not null default now()
);
