-- GD4 shared PostgreSQL contract.
-- Vân's data loader inserts the selected MTG-Jamendo recordings here.
-- PostgreSQL init scripts run only when the data volume is first created.

CREATE TABLE IF NOT EXISTS public.recordings (
    recording_id   TEXT PRIMARY KEY,
    jamendo_id     BIGINT UNIQUE,
    title          TEXT NOT NULL,
    artist_id      TEXT,
    artist_name    TEXT,
    album_id       TEXT,
    album_name     TEXT,
    genres         TEXT[] NOT NULL DEFAULT '{}',
    moods          TEXT[] NOT NULL DEFAULT '{}',
    instruments    TEXT[] NOT NULL DEFAULT '{}',
    feature_vector DOUBLE PRECISION[],
    source_path    TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT recordings_jamendo_id_positive CHECK (jamendo_id IS NULL OR jamendo_id > 0)
);

CREATE INDEX IF NOT EXISTS idx_recordings_jamendo_id
    ON public.recordings (jamendo_id);
CREATE INDEX IF NOT EXISTS idx_recordings_artist_id
    ON public.recordings (artist_id);
CREATE INDEX IF NOT EXISTS idx_recordings_title
    ON public.recordings (title);

-- Latest result per recording. Each run also writes a timestamped CSV snapshot.
CREATE TABLE IF NOT EXISTS public.playability_checks (
    recording_id  TEXT PRIMARY KEY
                  REFERENCES public.recordings(recording_id) ON DELETE CASCADE,
    jamendo_id    BIGINT,
    api_found     BOOLEAN NOT NULL DEFAULT FALSE,
    is_playable   BOOLEAN NOT NULL DEFAULT FALSE,
    stream_url    TEXT,
    probe_status  INTEGER,
    error_message TEXT,
    checked_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_playability_checks_is_playable
    ON public.playability_checks (is_playable);
CREATE INDEX IF NOT EXISTS idx_playability_checks_checked_at
    ON public.playability_checks (checked_at DESC);
