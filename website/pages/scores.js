import Link from 'next/link';
import Layout from '@/components/Layout';
import { TRL_LEVELS, getStats } from '@/lib/papers';

export async function getStaticProps() {
  return { props: { stats: getStats() } };
}

/** Chart geometry. The plot area sits inside fixed margins. */
const W = 560;
const H = 360;
const M = { top: 16, right: 16, bottom: 44, left: 48 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;

const xOf = (score) => M.left + ((score - 1) / 9) * PW;
const yOf = (trl) => M.top + PH - ((trl - 1) / 8) * PH;

function strength(rho) {
  const a = Math.abs(rho);
  if (a < 0.2) return 'no meaningful';
  if (a < 0.4) return 'a weak';
  if (a < 0.6) return 'a moderate';
  return 'a strong';
}

/**
 * Plot each paper once. Scores land on a small grid, so papers that share a
 * position are drawn as one circle sized by how many there are, rather than
 * stacked invisibly on top of each other.
 */
function Scatter({ points }) {
  const groups = new Map();
  points.forEach((p) => {
    const key = `${Math.round(p.score * 2) / 2}|${p.trl}`;
    const g = groups.get(key) ?? { score: Math.round(p.score * 2) / 2, trl: p.trl, n: 0 };
    g.n += 1;
    groups.set(key, g);
  });

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="chart"
      role="img"
      aria-label="Industrial relevance against technology readiness, one circle per group of papers"
    >
      {Array.from({ length: 9 }, (_, i) => i + 1).map((t) => (
        <g key={`y${t}`}>
          <line x1={M.left} x2={W - M.right} y1={yOf(t)} y2={yOf(t)} className="chart-grid" />
          <text x={M.left - 8} y={yOf(t) + 4} className="chart-tick" textAnchor="end">
            {t}
          </text>
        </g>
      ))}
      {Array.from({ length: 10 }, (_, i) => i + 1).map((s) => (
        <text key={`x${s}`} x={xOf(s)} y={H - M.bottom + 18} className="chart-tick" textAnchor="middle">
          {s}
        </text>
      ))}
      <text x={M.left + PW / 2} y={H - 6} className="chart-label" textAnchor="middle">
        Industrial relevance (1 to 10)
      </text>
      <text
        x={14}
        y={M.top + PH / 2}
        className="chart-label"
        textAnchor="middle"
        transform={`rotate(-90 14 ${M.top + PH / 2})`}
      >
        TRL (1 to 9)
      </text>
      {[...groups.values()].map((g) => (
        <circle
          key={`${g.score}-${g.trl}`}
          cx={xOf(g.score)}
          cy={yOf(g.trl)}
          r={4 + Math.sqrt(g.n) * 3}
          className="chart-point"
        >
          <title>
            {g.n} paper{g.n === 1 ? '' : 's'} at relevance {g.score}, TRL {g.trl}
          </title>
        </circle>
      ))}
    </svg>
  );
}

export default function Scores({ stats }) {
  const two = stats.two_scores ?? { pairs: 0, points: [], disagreements: [] };
  const rho = two.spearman;

  return (
    <Layout
      title="Two scores compared"
      description="Industrial relevance compared with Technology Readiness Level across the corpus."
    >
      <div className="prose">
        <h1>Two scores, compared</h1>
        <p className="page-sub">
          Every paper gets two independent readings from its summary. The
          industrial relevance score was designed for this project and has not
          yet been validated against expert judgement. Technology Readiness
          Level is a published nine-point scale, so it can be checked against
          its definition. Comparing them is a way to benchmark the first
          against the second.
        </p>

        {two.pairs === 0 ? (
          <p className="summary-note">
            No paper has both scores yet. This page fills in as the pipeline
            assesses readiness.
          </p>
        ) : (
          <>
            <div className="stat-row">
              <div className="stat">
                <div className="stat-value ox-num">{two.pairs}</div>
                <div className="stat-label">papers with both scores</div>
              </div>
              <div className="stat">
                <div className="stat-value ox-num">
                  {rho === null || rho === undefined ? 'n/a' : rho.toFixed(2)}
                </div>
                <div className="stat-label">Spearman rank correlation</div>
              </div>
            </div>

            {rho !== null && rho !== undefined ? (
              <p>
                Across these papers the two scores show {strength(rho)}{' '}
                {rho >= 0 ? 'positive' : 'negative'} relationship.
                {two.indicative_only ? (
                  <strong>
                    {' '}
                    With fewer than 30 papers this is indicative only and
                    should not be read as a finding.
                  </strong>
                ) : null}
              </p>
            ) : null}

            <Scatter points={two.points ?? []} />

            <p className="summary-note">
              Rank correlation is used because neither scale has equal steps:
              the gap from TRL 4 to 5 is not the same as from 8 to 9.
            </p>

            {two.disagreements?.length ? (
              <>
                <h2 className="section-title">Where the scores disagree most</h2>
                <p>
                  A paper can matter a great deal to practitioners while being
                  far from deployable, or the reverse. These are the papers
                  where the two readings are furthest apart, and the ones most
                  worth a human look.
                </p>
                <ul className="disagree-list">
                  {two.disagreements.map((d) => (
                    <li key={d.id}>
                      <Link href={`/papers/${d.id}/`}>{d.title}</Link>
                      <span className="disagree-scores ox-num">
                        relevance {Number(d.score).toFixed(1)} · TRL {d.trl} (
                        {TRL_LEVELS[d.trl]})
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </>
        )}

        <p>
          <Link href="/about/#trl">How each TRL level is defined</Link>
        </p>
      </div>
    </Layout>
  );
}
