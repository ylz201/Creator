-- Skills library schema (PostgreSQL + pgvector)
-- Adjust embedding dimensions to your model (e.g., 1536 or 3072).

CREATE EXTENSION IF NOT EXISTS vector;

-- Core skills table (logical skill entity)
CREATE TABLE IF NOT EXISTS skills (
  id UUID PRIMARY KEY,
  name TEXT NOT NULL,
  domain TEXT,                 -- e.g., tiktok, shopify, generic
  description TEXT NOT NULL,
  latest_version INTEGER,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Versioned skill payloads
CREATE TABLE IF NOT EXISTS skill_versions (
  skill_id UUID REFERENCES skills(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', -- draft|published|deprecated
  symbolic_schema JSONB NOT NULL,        -- HTN/PDDL-like schema
  exec_code TEXT NOT NULL,               -- parameterized Python code (MCP client)
  policy JSONB NOT NULL DEFAULT '{}',    -- requires_hitl, network scopes, rate limits
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  published_at TIMESTAMPTZ,
  PRIMARY KEY (skill_id, version)
);

-- Embeddings for RAG (per version) - default 1536 dim; change as needed
DO $$ BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name='skill_embeddings' AND column_name='embedding'
  ) THEN
    CREATE TABLE skill_embeddings (
      skill_id UUID,
      version INTEGER,
      embedding vector(1536) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      PRIMARY KEY (skill_id, version),
      FOREIGN KEY (skill_id, version) REFERENCES skill_versions(skill_id, version) ON DELETE CASCADE
    );
  END IF;
END $$;

-- Dependencies between skill versions
CREATE TABLE IF NOT EXISTS skill_dependencies (
  skill_id UUID,
  version INTEGER,
  depends_on_skill_id UUID,
  depends_on_version INTEGER,
  PRIMARY KEY (skill_id, version, depends_on_skill_id, depends_on_version),
  FOREIGN KEY (skill_id, version) REFERENCES skill_versions(skill_id, version) ON DELETE CASCADE,
  FOREIGN KEY (depends_on_skill_id, depends_on_version) REFERENCES skill_versions(skill_id, version) ON DELETE RESTRICT
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_skills_domain ON skills(domain);
CREATE INDEX IF NOT EXISTS idx_skill_versions_status ON skill_versions(status);

-- Vector index (IVFFLAT) - requires ANALYZE and a suitable lists parameter
-- Example: CREATE INDEX ... USING ivfflat (embedding vector_l2_ops) WITH (lists = 100);
DO $$ BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_indexes WHERE schemaname = ANY (current_schemas(false)) AND indexname = 'idx_skill_embeddings_l2'
  ) THEN
    EXECUTE 'CREATE INDEX idx_skill_embeddings_l2 ON skill_embeddings USING ivfflat (embedding vector_l2_ops) WITH (lists = 100)';
  END IF;
END $$;

-- Updated_at trigger
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_skills_updated_at ON skills;
CREATE TRIGGER trg_skills_updated_at BEFORE UPDATE ON skills FOR EACH ROW EXECUTE FUNCTION set_updated_at();

