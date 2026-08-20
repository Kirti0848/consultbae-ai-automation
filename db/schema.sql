-- ConsultBae merged database schema
-- One person can appear in 1-3 source systems. `people` is the single
-- source of truth after matching/dedup. Every row keeps a `sources` trail
-- so we never lose where a piece of data came from.

CREATE TABLE IF NOT EXISTS people (
    person_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name           TEXT NOT NULL,
    email               TEXT,                 -- normalized lowercase, may be NULL (cbnexus has no email)
    phone               TEXT,                 -- normalized to 10-digit Indian mobile, may be NULL (gig_workers has no phone)
    city                TEXT,
    sources             TEXT NOT NULL,         -- comma list: naukri,gig_worker,cbnexus
    match_confidence     TEXT NOT NULL,         -- 'high' (matched on email or phone) | 'single_source' | 'flagged'

    -- naukri (source1) fields
    experience_years    REAL,
    current_ctc_annual_inr INTEGER,            -- normalized to annual rupees (lakh values * 100000)
    applied_date         TEXT,                  -- ISO yyyy-mm-dd

    -- gig_workers (source2) fields
    gig_rate_per_hour_inr REAL,                -- normalized to INR/hour (k/month converted @ 160 hrs/month)
    gig_status            TEXT,                  -- active/inactive/paused, normalized lowercase

    -- cbnexus (source3) fields
    cb_verified           TEXT,                  -- 'Y' / 'N'
    cb_projects_completed INTEGER,

    -- union of all skills seen across sources, deduped + lowercased
    skills                TEXT,

    created_at            TEXT DEFAULT (datetime('now'))
);

-- Every raw row we ingested, and which person_id it resolved to.
-- This is the audit trail for how matching decisions were made.
CREATE TABLE IF NOT EXISTS source_rows (
    row_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT NOT NULL,       -- naukri | gig_worker | cbnexus
    raw_json     TEXT NOT NULL,       -- original row as JSON
    person_id    INTEGER,             -- resolved match (FK -> people)
    issue_notes  TEXT,                -- any cleaning/matching notes for this row
    FOREIGN KEY (person_id) REFERENCES people(person_id)
);

-- Task 3: audio submissions from the mini collection app.
CREATE TABLE IF NOT EXISTS audio_submissions (
    submission_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id       INTEGER,                 -- linked if phone matches an existing person
    name            TEXT NOT NULL,
    phone           TEXT NOT NULL,
    filename        TEXT NOT NULL,
    filepath        TEXT NOT NULL,
    duration_sec    REAL,
    sample_rate_hz  INTEGER,
    bitrate_kbps    REAL,
    loudness_dbfs   REAL,
    noise_estimate  TEXT,               -- rough quality label (bonus)
    submitted_at    TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (person_id) REFERENCES people(person_id)
);
