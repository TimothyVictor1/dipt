import Link from 'next/link';
import { REVIEW_STATES } from '@/lib/papers';

/**
 * Industrial-relevance score badge. Soft semantic colour: green 8+, amber 5-7,
 * neutral below. `withLabel` appends " / 10" for the detail-page metric.
 */
export function ScoreChip({ score, withLabel = false }) {
  if (score === null || score === undefined) return null;
  const band = score >= 8 ? 'high' : score >= 5 ? 'mid' : 'low';
  return (
    <span className={`score score-${band}`} title="Industrial relevance, 1 to 10">
      {Number(score).toFixed(1)}
      {withLabel ? <span className="score-cap">&nbsp;/ 10</span> : null}
    </span>
  );
}

/**
 * Technology Readiness Level badge. Deliberately neutral in colour: a low TRL
 * is not a bad paper, it is an early one, and colouring it red would say
 * otherwise.
 */
export function TrlChip({ trl }) {
  if (trl === null || trl === undefined) return null;
  return (
    <span className="trl" title={`Technology Readiness Level ${trl} of 9`}>
      TRL {trl}
    </span>
  );
}

/** Review-state badge. Approved papers carry none, so the list stays quiet. */
export function StateBadge({ state }) {
  if (!state || state === 'approved') return null;
  return (
    <span className={`state state-${state}`}>{REVIEW_STATES[state] ?? state}</span>
  );
}

/**
 * One result row in the results list: title, meta line, topic tags, scores.
 * `compact` is used by the related-papers rail, with a tighter tag cap.
 */
export default function PaperCard({ paper, compact = false }) {
  const authors = paper.authors ?? [];
  const cats = paper.categories ?? [];
  const tagCap = compact ? 2 : 3;

  return (
    <article className="result-row">
      <div className="result-main">
        <Link href={`/papers/${paper.id}/`} className="result-title">
          {paper.title}
        </Link>
        <div className="result-meta">
          {authors.slice(0, 3).join(', ')}
          {authors.length > 3 ? ' et al.' : ''}
          {paper.published_date ? ` · ${paper.published_date}` : ''}
          {paper.source ? ` · ${paper.source}` : ''}
        </div>
        {cats.length ? (
          <div className="result-tags">
            {cats.slice(0, tagCap).join(', ')}
            {cats.length > tagCap ? ` +${cats.length - tagCap}` : ''}
          </div>
        ) : null}
      </div>
      <div className="result-aside">
        <StateBadge state={paper.review_state} />
        <TrlChip trl={paper.trl} />
        <ScoreChip score={paper.score} />
      </div>
    </article>
  );
}
