-- DIPT migration 004: a one-page detailed summary for each paper.
--
-- The four-part summary (problem, method, findings, implications, two to
-- three sentences each) stays exactly as it is. This table holds a second,
-- longer reading of the same paper: about a page, under fixed headings, about
-- the paper only, with no scores. It is written by the `detail` stage.
--
-- Append-only, like the other judgement tables: a paper summarised again gets
-- a new row, and the website shows the latest. `parts` holds the headed
-- sections as JSON so the website can lay them out; `body` holds the same
-- text as plain text for the dashboard and for search.
--
-- Additive and idempotent. Applied as the application role, like 002 and 003:
--
--     psql -U dipt_user -d dipt -f migrations/004_detailed_summaries.sql

BEGIN;

CREATE TABLE IF NOT EXISTS dipt_app.detailed_summaries (
    id              SERIAL PRIMARY KEY,
    paper_id        INTEGER NOT NULL
                    REFERENCES public.papers(id) ON DELETE CASCADE,
    parts           JSONB NOT NULL,
    body            TEXT NOT NULL,
    word_count      INTEGER NOT NULL,
    strategy        VARCHAR(32) NOT NULL,
    chars_total     INTEGER NOT NULL,
    chars_read      INTEGER NOT NULL,
    rounds          INTEGER NOT NULL DEFAULT 0,
    model_notes     VARCHAR(100),
    model_write     VARCHAR(100) NOT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT detailed_strategy_check
        CHECK (strategy IN ('single', 'sectioned')),
    CONSTRAINT detailed_chars_check
        CHECK (chars_total >= 0 AND chars_read >= 0)
);

CREATE INDEX IF NOT EXISTS detailed_paper_idx
    ON dipt_app.detailed_summaries (paper_id, created_at DESC);

COMMIT;
