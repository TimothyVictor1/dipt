import Layout from '@/components/Layout';
import {
  RELEVANCE_CLASSES,
  SE_EXTENT,
  getExcludedPapers,
  getStats,
} from '@/lib/papers';

export async function getStaticProps() {
  return { props: { excluded: getExcludedPapers(), stats: getStats() } };
}

/**
 * The selection, published so it can be judged and not only its output.
 *
 * Every paper that reaches this site was first graded on how close it sits to
 * Software Engineering. This page lists the papers that were left out, with
 * the reason recorded at the time, so a reader can disagree with a specific
 * decision instead of with the system in general.
 */
export default function Selection({ excluded, stats }) {
  const classes = stats.relevance_classes ?? {};
  const graded = Object.values(classes).reduce((a, b) => a + b, 0);

  return (
    <Layout
      title="Selection"
      description="Papers left out of the corpus, and why."
    >
      <div className="prose">
        <h1>Selection</h1>
        <p className="page-sub">
          Every fetched paper is read in full and graded on how close it sits
          to Software Engineering before any summary is written. A paper is
          listed when Software Engineering is its subject, or when it is
          close to Software Engineering and Software Engineering is a
          substantial part of it. Everything else is left out: general
          computer science, work outside Software Engineering, and papers that
          only touch it, such as a machine learning or hardware paper with a
          minor software angle. Left-out papers are kept, not deleted, and they
          are listed here with the recorded reason so that any single decision
          can be questioned.
        </p>

        {graded ? (
          <>
            <h2 className="section-title">Grades of the papers listed on this site</h2>
            <ul className="cat-list">
              {Object.entries(RELEVANCE_CLASSES).map(([key, label]) =>
                classes[key] ? (
                  <li key={key}>
                    <span>
                      <span className="cat-name">{label}</span>
                    </span>
                    <span className="cat-count ox-num">{classes[key]}</span>
                  </li>
                ) : null
              )}
            </ul>
          </>
        ) : null}

        <h2 className="section-title">
          Left out ({excluded.length} paper{excluded.length === 1 ? '' : 's'})
        </h2>
        {excluded.length === 0 ? (
          <p className="summary-note">
            No paper has been left out yet. Papers appear here as the
            selection stage grades the backlog.
          </p>
        ) : (
          <div className="excluded-list">
            {excluded.map((p) => (
              <article key={p.id} className="excluded-row">
                <div className="result-main">
                  {p.url ? (
                    <a href={p.url} target="_blank" rel="noreferrer" className="result-title">
                      {p.title}
                    </a>
                  ) : (
                    <span className="result-title">{p.title}</span>
                  )}
                  <div className="result-meta">
                    {(p.authors ?? []).slice(0, 3).join(', ')}
                    {(p.authors ?? []).length > 3 ? ' et al.' : ''}
                    {p.published_date ? ` · ${p.published_date}` : ''}
                    {p.source ? ` · ${p.source}` : ''}
                  </div>
                  <p className="excluded-reason">
                    <strong>
                      {RELEVANCE_CLASSES[p.relevance_class] ?? p.relevance_class}
                    </strong>
                    {p.se_extent
                      ? `, SE share ${SE_EXTENT[p.se_extent] ?? p.se_extent}`
                      : ''}
                    {p.reason ? `. ${p.reason}` : '.'}
                  </p>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </Layout>
  );
}
