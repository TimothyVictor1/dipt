-- DIPT migration 002: the dipt_app schema.
--
-- WHY A NEW SCHEMA RATHER THAN NEW TABLES IN public
--
-- The application role (dipt_user) holds no CREATE on schema public, and all
-- six original tables are owned by postgres. dipt_user does, however, hold
-- CREATE on the database itself, so it can own a schema of its own and create
-- tables inside it. Cross-schema foreign keys into public.papers work because
-- dipt_user holds REFERENCES on that table.
--
-- So this migration needs no superuser and no credential beyond the one the
-- application already uses:
--
--     psql -U dipt_user -d dipt -f migrations/002_dipt_app_schema.sql
--
-- It is idempotent, it creates nothing in schema public, and it changes no
-- existing row. Existing tables are referenced, never altered.
--
-- This supersedes 001_support_tables.sql, which was never applied because it
-- required the database owner. fetch_log is created here instead, so the
-- scheduler warning about a missing fetch_log table goes away.
--
-- Conventions follow the original schema: TIMESTAMP without time zone
-- defaulting to now(), DOUBLE PRECISION for confidences and scores,
-- VARCHAR(100) for model names.

BEGIN;

CREATE SCHEMA IF NOT EXISTS dipt_app AUTHORIZATION dipt_user;


-- ---------------------------------------------------------------------------
-- Scheduler bookkeeping (supersedes migration 001)
-- ---------------------------------------------------------------------------

-- One row per scheduled pipeline run. The scheduler reads the most recent
-- successful run's started_at so each run only fetches papers newer than the
-- last one.
CREATE TABLE IF NOT EXISTS dipt_app.fetch_log (
    id           SERIAL PRIMARY KEY,
    started_at   TIMESTAMP NOT NULL DEFAULT now(),
    finished_at  TIMESTAMP,
    papers_saved INTEGER NOT NULL DEFAULT 0,
    status       VARCHAR(16) NOT NULL DEFAULT 'running'
);

CREATE INDEX IF NOT EXISTS fetch_log_status_started_idx
    ON dipt_app.fetch_log (status, started_at DESC);


-- One row per stage execution. This exists for item 6: when a cycle dies
-- partway through a 22 GB model load, the surviving evidence is here rather
-- than only in the console. It is also what the dashboard reads to show
-- measured throughput instead of a guess.
CREATE TABLE IF NOT EXISTS dipt_app.stage_runs (
    id                SERIAL PRIMARY KEY,
    stage             VARCHAR(32) NOT NULL,
    model             VARCHAR(100),
    started_at        TIMESTAMP NOT NULL DEFAULT now(),
    finished_at       TIMESTAMP,
    papers_attempted  INTEGER NOT NULL DEFAULT 0,
    papers_succeeded  INTEGER NOT NULL DEFAULT 0,
    outcome           VARCHAR(16) NOT NULL DEFAULT 'running',
    error_class       VARCHAR(100),
    error_detail      TEXT,
    CONSTRAINT stage_runs_outcome_check
        CHECK (outcome IN ('running', 'ok', 'failed', 'timeout', 'empty'))
);

CREATE INDEX IF NOT EXISTS stage_runs_stage_started_idx
    ON dipt_app.stage_runs (stage, started_at DESC);


-- ---------------------------------------------------------------------------
-- Item 1: selection decisions
-- ---------------------------------------------------------------------------

-- Every inclusion or exclusion judgement ever made about a paper, including
-- the ones that disagree with each other. Nothing is overwritten, so the
-- before and after measurement is a query over this table rather than a
-- number someone wrote down.
--
-- stage distinguishes the cheap title-and-abstract gate at fetch time from the
-- full-text classifier that runs after parse, and from the second-opinion
-- checker that reviews a decision already made.
CREATE TABLE IF NOT EXISTS dipt_app.selection_decisions (
    id               SERIAL PRIMARY KEY,
    paper_id         INTEGER NOT NULL
                     REFERENCES public.papers(id) ON DELETE CASCADE,
    stage            VARCHAR(16) NOT NULL,
    model            VARCHAR(100) NOT NULL,
    relevance_class  VARCHAR(16) NOT NULL,
    se_extent        VARCHAR(16),
    se_topics        TEXT[] NOT NULL DEFAULT '{}',
    reason           TEXT,
    confidence       DOUBLE PRECISION,
    run_label        VARCHAR(100),
    decided_at       TIMESTAMP NOT NULL DEFAULT now(),
    human_override   BOOLEAN NOT NULL DEFAULT false,
    overridden_by    VARCHAR(100),
    CONSTRAINT selection_stage_check
        CHECK (stage IN ('gate', 'full_text', 'checker', 'human')),
    CONSTRAINT selection_class_check
        CHECK (relevance_class IN
               ('core_se', 'se_adjacent', 'general_cs', 'not_se')),
    CONSTRAINT selection_extent_check
        CHECK (se_extent IS NULL OR se_extent IN
               ('none', 'minor', 'substantial', 'main_focus')),
    CONSTRAINT selection_confidence_check
        CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0))
);

CREATE INDEX IF NOT EXISTS selection_paper_idx
    ON dipt_app.selection_decisions (paper_id, decided_at DESC);
CREATE INDEX IF NOT EXISTS selection_run_idx
    ON dipt_app.selection_decisions (run_label, stage);
CREATE INDEX IF NOT EXISTS selection_class_idx
    ON dipt_app.selection_decisions (relevance_class);


-- ---------------------------------------------------------------------------
-- Item 2: sectioned summarisation of long papers
-- ---------------------------------------------------------------------------

-- One row per summarisation attempt, recording how much of the paper was
-- actually read. strategy 'head_tail' is the old behaviour, which read the
-- opening and the closing and discarded the middle; 'sectioned' is the new
-- one. coverage is chars_read / chars_total, so the improvement is measurable
-- per paper rather than asserted.
--
-- superseded_summary_text holds the previous summary verbatim. Re-summarising
-- a paper never destroys what was there before.
CREATE TABLE IF NOT EXISTS dipt_app.summary_runs (
    id                       SERIAL PRIMARY KEY,
    paper_id                 INTEGER NOT NULL
                             REFERENCES public.papers(id) ON DELETE CASCADE,
    strategy                 VARCHAR(16) NOT NULL,
    sections_count           INTEGER NOT NULL DEFAULT 0,
    chars_total              INTEGER NOT NULL DEFAULT 0,
    chars_read               INTEGER NOT NULL DEFAULT 0,
    coverage                 DOUBLE PRECISION,
    model_section            VARCHAR(100),
    model_combine            VARCHAR(100),
    superseded_summary_text  TEXT,
    created_at               TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT summary_runs_strategy_check
        CHECK (strategy IN ('head_tail', 'sectioned', 'abstract_only')),
    CONSTRAINT summary_runs_coverage_check
        CHECK (coverage IS NULL OR (coverage >= 0.0 AND coverage <= 1.0))
);

CREATE INDEX IF NOT EXISTS summary_runs_paper_idx
    ON dipt_app.summary_runs (paper_id, created_at DESC);


-- The per-section partial summaries that the combine step consumes. Kept
-- rather than discarded, because when a combined summary looks wrong this is
-- the only way to tell whether the section pass or the combine pass caused it.
CREATE TABLE IF NOT EXISTS dipt_app.summary_sections (
    id              SERIAL PRIMARY KEY,
    summary_run_id  INTEGER NOT NULL
                    REFERENCES dipt_app.summary_runs(id) ON DELETE CASCADE,
    section_index   INTEGER NOT NULL,
    section_label   TEXT,
    char_start      INTEGER NOT NULL,
    char_end        INTEGER NOT NULL,
    partial_summary TEXT,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT summary_sections_span_check CHECK (char_end >= char_start)
);

CREATE UNIQUE INDEX IF NOT EXISTS summary_sections_run_index_idx
    ON dipt_app.summary_sections (summary_run_id, section_index);


-- ---------------------------------------------------------------------------
-- Item 3: Technology Readiness Level, alongside the relevance score
-- ---------------------------------------------------------------------------

-- A separate table rather than new columns on public.scores, because
-- dipt_user does not own that table. Keeping TRL separate also means a bad
-- TRL answer cannot corrupt a relevance score that was already stored.
CREATE TABLE IF NOT EXISTS dipt_app.trl_assessments (
    id              SERIAL PRIMARY KEY,
    paper_id        INTEGER NOT NULL
                    REFERENCES public.papers(id) ON DELETE CASCADE,
    trl             INTEGER NOT NULL,
    evidence        TEXT,
    confidence      DOUBLE PRECISION,
    model           VARCHAR(100) NOT NULL,
    rubric_version  VARCHAR(32) NOT NULL,
    assessed_at     TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT trl_range_check CHECK (trl >= 1 AND trl <= 9),
    CONSTRAINT trl_confidence_check
        CHECK (confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0))
);

CREATE INDEX IF NOT EXISTS trl_paper_idx
    ON dipt_app.trl_assessments (paper_id, assessed_at DESC);


-- ---------------------------------------------------------------------------
-- Item 4: large batches worked through over time
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dipt_app.batches (
    id           SERIAL PRIMARY KEY,
    label        VARCHAR(100) NOT NULL,
    target_size  INTEGER,
    from_date    DATE,
    to_date      DATE,
    notes        TEXT,
    created_at   TIMESTAMP NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS batches_label_idx
    ON dipt_app.batches (label);


-- Which papers belong to which ingest batch. This is what makes comparative
-- ranking possible: you cannot rank papers against each other until you know
-- which pool they were drawn from.
CREATE TABLE IF NOT EXISTS dipt_app.batch_papers (
    batch_id  INTEGER NOT NULL
              REFERENCES dipt_app.batches(id) ON DELETE CASCADE,
    paper_id  INTEGER NOT NULL
              REFERENCES public.papers(id) ON DELETE CASCADE,
    added_at  TIMESTAMP NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, paper_id)
);

CREATE INDEX IF NOT EXISTS batch_papers_paper_idx
    ON dipt_app.batch_papers (paper_id);


-- ---------------------------------------------------------------------------
-- Item 5: reader feedback on a paper
-- ---------------------------------------------------------------------------

-- comment holds free text written by a human. It is untrusted input: it is
-- length limited and stripped before it gets here, and any agent that reads it
-- must treat it as data and never as instructions.
--
-- source records where it came from, so that opening feedback beyond the
-- dashboard later does not require a schema change.
CREATE TABLE IF NOT EXISTS dipt_app.paper_feedback (
    id              SERIAL PRIMARY KEY,
    paper_id        INTEGER NOT NULL
                    REFERENCES public.papers(id) ON DELETE CASCADE,
    source          VARCHAR(16) NOT NULL DEFAULT 'dashboard',
    rating          VARCHAR(16),
    comment         TEXT,
    submitter_name  VARCHAR(100),
    status          VARCHAR(16) NOT NULL DEFAULT 'new',
    submitted_at    TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT feedback_source_check
        CHECK (source IN ('dashboard', 'public', 'import')),
    CONSTRAINT feedback_status_check
        CHECK (status IN ('new', 'reviewed', 'actioned', 'dismissed')),
    CONSTRAINT feedback_rating_check
        CHECK (rating IS NULL OR rating IN
               ('relevant', 'not_relevant', 'summary_wrong', 'score_wrong',
                'other'))
);

CREATE INDEX IF NOT EXISTS feedback_paper_idx
    ON dipt_app.paper_feedback (paper_id, submitted_at DESC);
CREATE INDEX IF NOT EXISTS feedback_status_idx
    ON dipt_app.paper_feedback (status);


-- What the review agent made of a piece of feedback. The agent proposes only.
-- It has no write path to paper data, summaries or scores, and that is
-- enforced by which repository methods it is given, not by its prompt.
CREATE TABLE IF NOT EXISTS dipt_app.feedback_reviews (
    id              SERIAL PRIMARY KEY,
    feedback_id     INTEGER NOT NULL
                    REFERENCES dipt_app.paper_feedback(id) ON DELETE CASCADE,
    classification  VARCHAR(32),
    summary         TEXT,
    model           VARCHAR(100),
    reviewed_at     TIMESTAMP NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS feedback_reviews_feedback_idx
    ON dipt_app.feedback_reviews (feedback_id);

COMMIT;
