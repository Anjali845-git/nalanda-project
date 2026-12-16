-- Row-level security for Postgres (Supabase). The API applies this file itself
-- every time it starts (database.init_db), so it must stay safe to re-run.
--
-- The API sets, per transaction:
--   ngis.unit_ids = '4,5'   → the offices this request may touch
--   ngis.worker   = 'on'    → background worker (serves every office)
-- Rows outside the list are invisible and unwritable, even if application code
-- forgets a filter. This is a second wall behind the API's own checks.
--
-- IMPORTANT: connect the app as a normal role (NOT `postgres`/superuser —
-- superusers bypass RLS). FORCE makes the policies apply to the table owner too.

CREATE OR REPLACE FUNCTION ngis_visible(unit integer) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('ngis.worker', true), '') = 'on'
      OR unit = ANY (string_to_array(nullif(current_setting('ngis.unit_ids', true), ''), ',')::int[])
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['letters', 'corrections', 'devices', 'events', 'pairings',
                           'officers', 'contacts', 'issue_links', 'feature_flags', 'translations', 'photos', 'followups', 'ai_usage', 'rule_docs', 'rule_chunks',
                           'custom_categories', 'deadline_rules', 'escalations', 'consents',
                           'licences', 'draft_examples', 'reminders', 'letter_vectors'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (ngis_visible(unit_id)) '
                   'WITH CHECK (ngis_visible(unit_id))', t);
  END LOOP;
END $$;

-- Device-token and pairing lookups happen before we know the office, so the
-- lookup itself must see the row. Hashes are unguessable; allow SELECT by hash.
DROP POLICY IF EXISTS lookup_by_hash ON devices;
CREATE POLICY lookup_by_hash ON devices FOR SELECT USING (true);
DROP POLICY IF EXISTS lookup_by_hash ON pairings;
CREATE POLICY lookup_by_hash ON pairings FOR SELECT USING (true);

-- jobs: the API queues work for a letter it may see (INSERT … RETURNING needs
-- SELECT too); only the worker may claim or finish a job.
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS worker_only ON jobs;
CREATE POLICY worker_only ON jobs USING (coalesce(current_setting('ngis.worker', true), '') = 'on');
DROP POLICY IF EXISTS queue_own_letters ON jobs;
CREATE POLICY queue_own_letters ON jobs FOR INSERT
  WITH CHECK (EXISTS (SELECT 1 FROM letters l WHERE l.id = letter_id AND ngis_visible(l.unit_id)));
DROP POLICY IF EXISTS see_own_jobs ON jobs;
CREATE POLICY see_own_jobs ON jobs FOR SELECT
  USING (EXISTS (SELECT 1 FROM letters l WHERE l.id = letter_id AND ngis_visible(l.unit_id)));
