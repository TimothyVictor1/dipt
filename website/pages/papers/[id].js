import { useState } from 'react';
import Link from 'next/link';
import Layout from '@/components/Layout';
import PaperCard from '@/components/PaperCard';
import ShareBox from '@/components/ShareBox';
import FeedbackForm from '@/components/FeedbackForm';
import {
  RELEVANCE_CLASSES,
  REVIEW_STATES,
  SE_EXTENT,
  TRL_LEVELS,
  getAllPapers,
  getDetailedSummary,
  getPaperById,
  getRelatedPapers,
} from '@/lib/papers';

export async function getStaticPaths() {
  return {
    paths: getAllPapers().map((p) => ({ params: { id: String(p.id) } })),
    fallback: false,
  };
}

export async function getStaticProps({ params }) {
  const paper = getPaperById(params.id);
  if (!paper) return { notFound: true };
  return {
    props: {
      paper,
      related: getRelatedPapers(params.id, 6),
      detailed: getDetailedSummary(params.id),
    },
  };
}

const SECTIONS = [
  ['research_problem', 'Research problem'],
  ['methodology', 'Methodology'],
  ['key_findings', 'Key findings'],
  ['industrial_implications', 'Industrial implications'],
];

function relevanceWord(score) {
  if (score === null || score === undefined) return null;
  if (score >= 8) return 'High relevance';
  if (score >= 5) return 'Moderate relevance';
  return 'Limited relevance';
}

const STATE_NOTE = {
  in_review:
    'This paper has been summarised but has not yet been through scoring and the automated consistency check. Treat it as a draft.',
  flagged:
    'The automated consistency check found a problem it could not fix, so this paper is waiting for a human to look at it.',
};

function coverageNote(paper) {
  if (paper.summary_strategy === 'sectioned' && paper.summary_coverage) {
    return `Summarised section by section from ${Math.round(
      paper.summary_coverage * 100
    )}% of the paper's text, excluding the reference list.`;
  }
  if (paper.summary_strategy === 'head_tail') {
    return "Summarised from the opening and closing of the paper's text.";
  }
  if (paper.summary_strategy === 'abstract_only') {
    return 'No full text was available, so this was summarised from the abstract.';
  }
  return null;
}

function DetailedSummary({ detailed }) {
  return (
    <>
      <dl className="summary-grid">
        {detailed.parts.map((part) => (
          <div key={part.heading} className="summary-item">
            <dt>{part.heading}</dt>
            <dd>{part.text}</dd>
          </div>
        ))}
      </dl>
      <p className="summary-note">
        About {detailed.word_count} words, written by a local language model
        running on the research group&apos;s own machine
        {detailed.coverage
          ? ` from ${Math.round(detailed.coverage * 100)}% of the paper's text, excluding the reference list`
          : ''}
        . It describes the paper only; it is not a review.
      </p>
    </>
  );
}

export default function PaperPage({ paper, related, detailed }) {
  const [view, setView] = useState('short');
  const authors = paper.authors ?? [];
  const cats = paper.categories ?? [];
  const slugs = paper.category_slugs ?? [];
  const topCat = cats[0];
  const topSlug = slugs[0];
  const hasSections = SECTIONS.some(([k]) => paper.summary?.[k]);
  const hasScore = paper.score !== null && paper.score !== undefined;
  const hasTrl = paper.trl !== null && paper.trl !== undefined;
  const state = paper.review_state ?? 'approved';
  const coverage = coverageNote(paper);

  return (
    <Layout title={paper.title} description={paper.summary?.research_problem}>
      <article className="entity">
        <div className="entity-meta-row">
          <Link href="/">← Papers</Link>
          {topCat ? (
            <>
              <span className="crumb-sep">/</span>
              <Link href={`/categories/${topSlug}/`}>{topCat}</Link>
            </>
          ) : null}
          <span className="spacer" />
          {paper.url ? (
            <a href={paper.url} target="_blank" rel="noreferrer">
              {paper.doi ? `doi:${paper.doi}` : 'Original paper'}
            </a>
          ) : null}
        </div>

        <h1 className="entity-title">{paper.title}</h1>
        <p className="entity-byline">
          {authors.slice(0, 6).join(', ')}
          {authors.length > 6 ? ` +${authors.length - 6} more` : ''}
          {paper.published_date ? ` · ${paper.published_date}` : ''}
          {paper.source ? ` · ${paper.source}` : ''}
        </p>

        {STATE_NOTE[state] ? (
          <p className={`state-banner state-${state}`}>
            <strong>{REVIEW_STATES[state]}.</strong> {STATE_NOTE[state]}
          </p>
        ) : null}

        {cats.length ? (
          <div className="entity-links">
            {cats.map((name, i) => (
              <Link key={i} href={`/categories/${slugs[i]}/`} className="tag">
                {name}
              </Link>
            ))}
          </div>
        ) : null}

        <div className="entity-body">
          <div>
            <section className="entity-card">
              <div className="summary-head">
                <h2>Summary</h2>
                {detailed ? (
                  <div className="summary-tabs" role="tablist" aria-label="Summary length">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={view === 'short'}
                      className="summary-tab"
                      onClick={() => setView('short')}
                    >
                      Short
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={view === 'detailed'}
                      className="summary-tab"
                      onClick={() => setView('detailed')}
                    >
                      Detailed (one page)
                    </button>
                  </div>
                ) : null}
              </div>
              {view === 'detailed' && detailed ? (
                <DetailedSummary detailed={detailed} />
              ) : hasSections ? (
                <dl className="summary-grid">
                  {SECTIONS.map(([key, label]) =>
                    paper.summary?.[key] ? (
                      <div key={key} className="summary-item">
                        <dt>{label}</dt>
                        <dd>{paper.summary[key]}</dd>
                      </div>
                    ) : null
                  )}
                </dl>
              ) : paper.summary_text ? (
                <pre className="summary-raw">{paper.summary_text}</pre>
              ) : (
                <p className="summary-note">
                  No summary is available for this paper.
                </p>
              )}
              {view === 'short' || !detailed ? (
                <p className="summary-note">
                  Generated by a local language model running on the research
                  group&apos;s own machine.
                  {coverage ? ` ${coverage}` : ''}
                  {detailed ? ' A one-page detailed summary is under Detailed.' : ''}
                </p>
              ) : null}

              {paper.abstract ? (
                <details className="entity-abstract">
                  <summary>Original abstract</summary>
                  <p>{paper.abstract}</p>
                </details>
              ) : null}
            </section>

            <FeedbackForm paperId={paper.id} paperTitle={paper.title} />

            {related.length ? (
              <section className="entity-related">
                <h2>Related papers</h2>
                <div className="serp-results">
                  {related.map((p) => (
                    <PaperCard key={p.id} paper={p} compact />
                  ))}
                </div>
                {topSlug ? (
                  <p className="entity-related-more">
                    <Link href={`/categories/${topSlug}/`}>
                      More in {topCat} →
                    </Link>
                  </p>
                ) : null}
              </section>
            ) : null}

            <ShareBox post={paper.share_post} title={paper.title} />
          </div>

          <aside className="entity-side">
            {hasScore ? (
              <div className="metrics">
                <h3>Industrial relevance</h3>
                <div className="metrics-score">
                  {Number(paper.score).toFixed(1)}
                  <span className="cap">/ 10</span>
                </div>
                <p className="metrics-word">{relevanceWord(paper.score)}</p>
                {paper.score_rationale ? (
                  <p className="metrics-why">{paper.score_rationale}</p>
                ) : null}
              </div>
            ) : (
              <div className="metrics">
                <h3>Industrial relevance</h3>
                <p className="metrics-why">Not scored yet.</p>
              </div>
            )}

            {hasTrl ? (
              <div className="metrics">
                <h3>Technology readiness</h3>
                <div className="metrics-score">
                  {paper.trl}
                  <span className="cap">/ 9</span>
                </div>
                <p className="metrics-word">{TRL_LEVELS[paper.trl]}</p>
                {paper.trl_evidence ? (
                  <p className="metrics-why">“{paper.trl_evidence}”</p>
                ) : null}
                <p className="metrics-foot">
                  <Link href="/about/#trl">How TRL is judged</Link>
                </p>
              </div>
            ) : null}

            {paper.relevance_class ? (
              <div className="metrics">
                <h3>Software Engineering fit</h3>
                <p className="metrics-word">
                  {RELEVANCE_CLASSES[paper.relevance_class] ??
                    paper.relevance_class}
                </p>
                {/* "none" on a kept paper only comes from a person's decision,
                    which records the grade, not the share. */}
                {paper.se_extent && paper.se_extent !== 'none' ? (
                  <p className="metrics-why">
                    SE share of the paper: {SE_EXTENT[paper.se_extent] ?? paper.se_extent}.
                  </p>
                ) : null}
                {paper.selection_reason ? (
                  <p className="metrics-why">{paper.selection_reason}</p>
                ) : null}
              </div>
            ) : null}

            {cats.length ? (
              <div className="metrics">
                <h3>Topics</h3>
                <ul className="metrics-list">
                  {cats.map((name, i) => (
                    <li key={i}>
                      <Link href={`/categories/${slugs[i]}/`}>{name}</Link>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </aside>
        </div>
      </article>
    </Layout>
  );
}
