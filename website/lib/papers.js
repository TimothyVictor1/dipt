/**
 * Build-time data access.
 *
 * `data/papers.json` and `data/categories.json` are written by
 * `python -m dipt.site_export`. These helpers are only ever called from
 * `getStaticProps` / `getStaticPaths`, so the JSON is read once at build time
 * and inlined into the static pages; the browser never fetches it.
 */
import papersData from '@/data/papers.json';
import categoriesData from '@/data/categories.json';
import excludedData from '@/data/excluded.json';
import statsData from '@/data/stats.json';
import detailedData from '@/data/detailed.json';

/** A paper's one-page detailed summary, or null if it has none yet. */
export function getDetailedSummary(id) {
  return detailedData[String(id)] ?? null;
}

/** Short names for the European TRL scale, level 1 to 9. */
export const TRL_LEVELS = {
  1: 'Basic principles observed',
  2: 'Concept formulated',
  3: 'Proof of concept',
  4: 'Validated in the lab',
  5: 'Validated in a relevant environment',
  6: 'Demonstrated in a relevant environment',
  7: 'Prototype in operation',
  8: 'System complete and qualified',
  9: 'Proven in operation',
};

/** Software Engineering relevance grades, closest first. */
export const RELEVANCE_CLASSES = {
  core_se: 'Core Software Engineering',
  se_adjacent: 'SE-adjacent',
  general_cs: 'General computer science',
  not_se: 'Not Software Engineering',
};

export const SE_EXTENT = {
  main_focus: 'main focus',
  substantial: 'substantial',
  minor: 'minor',
  none: 'none',
};

/** Where a paper stands in the pipeline, in terms a reader can act on. */
export const REVIEW_STATES = {
  approved: 'Approved',
  in_review: 'In review',
  flagged: 'Flagged by QA',
};

export function getStats() {
  return statsData ?? {};
}

export function getExcludedPapers() {
  return excludedData?.papers ?? [];
}

export function getGeneratedAt() {
  return papersData.generated_at ?? null;
}

export function getAllPapers() {
  return papersData.papers ?? [];
}

/**
 * The fields a results-list card displays, and nothing else.
 *
 * List pages are pre-rendered with their data embedded in the page, so every
 * field passed here is downloaded by every visitor. Passing whole records
 * (abstract, summary, rationale, share post) made the home page 431 kB with
 * only 50 papers, and it would grow by megabytes as the corpus grows.
 */
export function toListItem(p) {
  return {
    id: p.id,
    title: p.title,
    authors: (p.authors ?? []).slice(0, 4),
    published_date: p.published_date ?? null,
    source: p.source ?? null,
    categories: p.categories ?? [],
    category_slugs: p.category_slugs ?? [],
    score: p.score ?? null,
    trl: p.trl ?? null,
    review_state: p.review_state ?? 'approved',
  };
}

export function getPaperById(id) {
  const wanted = String(id);
  return getAllPapers().find((p) => String(p.id) === wanted) ?? null;
}

export function getAllCategories() {
  return categoriesData ?? [];
}

export function getCategoryBySlug(slug) {
  return getAllCategories().find((c) => c.slug === slug) ?? null;
}

export function getPapersInCategory(slug) {
  return getAllPapers().filter((p) => (p.category_slugs ?? []).includes(slug));
}

/** Distinct source names present in the data, e.g. ['arxiv', 'openalex']. */
export function getSources() {
  return [...new Set(getAllPapers().map((p) => p.source).filter(Boolean))].sort();
}

/**
 * Papers most related to `id`: those sharing the most categories, then the
 * highest scored. Excludes the paper itself.
 */
export function getRelatedPapers(id, limit = 6) {
  const self = getPaperById(id);
  if (!self) return [];
  const mine = new Set(self.category_slugs ?? []);
  return getAllPapers()
    .filter((p) => String(p.id) !== String(id))
    .map((p) => ({
      p,
      shared: (p.category_slugs ?? []).filter((s) => mine.has(s)).length,
    }))
    .filter((x) => x.shared > 0)
    .sort(
      (a, b) => b.shared - a.shared || (b.p.score ?? 0) - (a.p.score ?? 0)
    )
    .slice(0, limit)
    .map((x) => toListItem(x.p));
}

/**
 * The compact record the client-side search index is built from. Keeping this
 * small keeps the inlined JSON on the home page small.
 */
export function getSearchIndex() {
  return getAllPapers().map((p) => ({
    id: p.id,
    title: p.title,
    authors: (p.authors ?? []).join(', '),
    categories: (p.categories ?? []).join(', '),
    problem: p.summary?.research_problem ?? '',
    findings: p.summary?.key_findings ?? '',
    score: p.score ?? null,
    trl: p.trl ?? null,
    published_date: p.published_date ?? null,
  }));
}
