-- DIPT migration 003: let imported feedback be de-duplicated.
--
-- Feedback left on the public website is stored by Netlify Forms, because the
-- research machine is not reachable from the internet. The scheduler pulls new
-- submissions into dipt_app.paper_feedback on each cycle. Without a record of
-- which submissions it has already imported, every cycle would import them
-- all again.
--
-- external_id holds the submission id Netlify assigned. It is NULL for
-- feedback entered in the dashboard, and a partial unique index enforces
-- uniqueness only where it is set.
--
-- Additive and idempotent. Applied as the application role, like 002:
--
--     psql -U dipt_user -d dipt -f migrations/003_feedback_external_id.sql

BEGIN;

ALTER TABLE dipt_app.paper_feedback
    ADD COLUMN IF NOT EXISTS external_id VARCHAR(64);

CREATE UNIQUE INDEX IF NOT EXISTS feedback_external_id_idx
    ON dipt_app.paper_feedback (external_id)
    WHERE external_id IS NOT NULL;

COMMIT;
