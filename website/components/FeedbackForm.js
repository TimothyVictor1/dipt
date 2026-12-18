import { useState } from 'react';
import { FEEDBACK_REPO } from '@/lib/site';

/** Must match the select options in public/__forms.html and the database. */
const RATINGS = [
  ['relevant', 'This is relevant to Software Engineering'],
  ['not_relevant', 'This should not be in the list'],
  ['summary_wrong', 'The summary is wrong or misleading'],
  ['score_wrong', 'A score looks wrong'],
  ['other', 'Something else'],
];

/** Kept in step with the importer, which truncates anything longer. */
const MAX_COMMENT = 2000;

function encode(fields) {
  return new URLSearchParams(fields).toString();
}

/**
 * The address of a new GitHub issue, filled in for this paper.
 *
 * The "Paper:" and "About:" lines are what `dipt.feedback` reads back when it
 * imports the issue, so their wording must stay in step with it.
 */
export function issueUrl(repo, paperId, paperTitle, rating, comment) {
  const title = `Feedback on paper ${paperId}: ${String(paperTitle).slice(0, 80)}`;
  const body = [
    '<!-- DIPT feedback. Please keep the Paper and About lines. -->',
    `Paper: ${paperId}`,
    `About: ${rating}`,
    '',
    'Comment:',
    comment.slice(0, MAX_COMMENT),
  ].join('\n');
  return `https://github.com/${repo}/issues/new?${encode({ title, body })}`;
}

/**
 * Feedback as a GitHub issue, for a site not hosted on Netlify.
 *
 * GitHub Pages has no form handling and the research machine is deliberately
 * not reachable from the internet, so the reader files a prefilled issue in
 * the site's public repository and the machine imports it on its next run.
 */
function IssueFeedback({ paperId, paperTitle }) {
  const [rating, setRating] = useState('relevant');
  const [comment, setComment] = useState('');
  const href = issueUrl(FEEDBACK_REPO, paperId, paperTitle, rating, comment);

  return (
    <section className="entity-card feedback">
      <h2>Feedback on this paper</h2>
      <div className="feedback-form">
        <label className="feedback-label">
          What is this about?
          <select value={rating} onChange={(e) => setRating(e.target.value)}>
            {RATINGS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="feedback-label">
          Comment
          <textarea
            value={comment}
            maxLength={MAX_COMMENT}
            rows={4}
            onChange={(e) => setComment(e.target.value)}
            placeholder="What should we know?"
          />
          <span className="feedback-count ox-num">
            {comment.length} / {MAX_COMMENT}
          </span>
        </label>
        <div className="feedback-actions">
          <a className="btn btn-primary" href={href} target="_blank" rel="noreferrer">
            Continue on GitHub
          </a>
        </div>
        <p className="summary-note">
          This opens a public GitHub issue with your feedback filled in; you
          need a free GitHub account to submit it. Please do not include
          personal information. Feedback is read by the research group and
          checked by a local language model.
        </p>
      </div>
    </section>
  );
}

/**
 * Feedback on one paper, collected by Netlify Forms.
 *
 * The submission is stored by Netlify, never by this site, and the research
 * machine pulls it in on its next scheduled run. Nothing on that machine is
 * reachable from the internet, which is why the form works this way.
 */
export default function FeedbackForm({ paperId, paperTitle }) {
  if (FEEDBACK_REPO) {
    return <IssueFeedback paperId={paperId} paperTitle={paperTitle} />;
  }
  return <NetlifyFeedback paperId={paperId} paperTitle={paperTitle} />;
}

function NetlifyFeedback({ paperId, paperTitle }) {
  const [rating, setRating] = useState('relevant');
  const [comment, setComment] = useState('');
  const [name, setName] = useState('');
  const [state, setState] = useState('idle');

  async function onSubmit(event) {
    event.preventDefault();
    if (state === 'sending') return;
    setState('sending');
    try {
      const response = await fetch('/__forms.html', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: encode({
          'form-name': 'paper-feedback',
          'bot-field': '',
          paper_id: String(paperId),
          paper_title: paperTitle,
          rating,
          comment: comment.slice(0, MAX_COMMENT),
          name: name.slice(0, 100),
        }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setState('sent');
    } catch {
      setState('failed');
    }
  }

  if (state === 'sent') {
    return (
      <section className="entity-card feedback">
        <h2>Feedback</h2>
        <p className="feedback-done">
          Thank you. Your feedback has been recorded and will be reviewed by the
          research group.
        </p>
      </section>
    );
  }

  return (
    <section className="entity-card feedback">
      <h2>Feedback on this paper</h2>
      <form onSubmit={onSubmit} className="feedback-form">
        <p className="hidden-field" aria-hidden="true">
          <label>
            Leave this empty
            <input name="bot-field" tabIndex={-1} autoComplete="off" />
          </label>
        </p>
        <label className="feedback-label">
          What is this about?
          <select value={rating} onChange={(e) => setRating(e.target.value)}>
            {RATINGS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="feedback-label">
          Comment
          <textarea
            value={comment}
            maxLength={MAX_COMMENT}
            rows={4}
            onChange={(e) => setComment(e.target.value)}
            placeholder="What should we know?"
          />
          <span className="feedback-count ox-num">
            {comment.length} / {MAX_COMMENT}
          </span>
        </label>
        <label className="feedback-label">
          Your name (optional)
          <input
            type="text"
            value={name}
            maxLength={100}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <div className="feedback-actions">
          <button
            type="submit"
            className="btn btn-primary"
            disabled={state === 'sending'}
          >
            {state === 'sending' ? 'Sending' : 'Send feedback'}
          </button>
          {state === 'failed' ? (
            <span className="feedback-error">
              Could not send. Please try again in a moment.
            </span>
          ) : null}
        </div>
        <p className="summary-note">
          Please do not include personal information. Feedback is read by the
          research group and checked by a local language model.
        </p>
      </form>
    </section>
  );
}
