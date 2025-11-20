-- Example: fetch Top-2 TikTok Shop skills for UK hotlist
-- :embedding should be a pgvector literal matching schema (1536 dims)
WITH params AS (
  SELECT
    CAST(:embedding AS vector(1536)) AS qvec,
    'tiktok'::text AS domain,
    'tiktok_shop_uk'::text AS site,
    2 AS k
),
ranked AS (
  SELECT s.id, sv.version, s.name, s.description, sv.status,
         sv.symbolic_schema->>'entry_category' AS entry_category,
         1 - (se.embedding <=> p.qvec) AS similarity
  FROM params p
  JOIN skills s ON s.domain = p.domain
  JOIN skill_versions sv ON sv.skill_id = s.id AND sv.status = 'published'
  JOIN skill_embeddings se ON se.skill_id = sv.skill_id AND se.version = sv.version
  WHERE sv.symbolic_schema->>'task' = 'collect_hot_products'
  ORDER BY se.embedding <=> p.qvec ASC
  LIMIT p.k
)
SELECT * FROM ranked;
