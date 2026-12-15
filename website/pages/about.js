import Link from 'next/link';
import Layout from '@/components/Layout';
import { RELEVANCE_CLASSES, TRL_LEVELS } from '@/lib/papers';

const TRL_DETAIL = {
  1: 'Theory or a position paper, with nothing built.',
  2: 'An approach is designed but not built.',
  3: 'A small implementation tried on toy or illustrative examples.',
  4: 'A working prototype evaluated on benchmarks, curated datasets or student participants.',
  5: 'Evaluated on real projects or real industrial data, but not in production use.',
  6: 'Deployed as a trial with real users on a real system.',
  7: 'Running in a real operational setting, still as a prototype.',
  8: 'A finished product, tested and qualified.',
  9: 'In production use at scale over time.',
};

const GRADE_DETAIL = {
  core_se:
    'The main contribution is about how software is built, tested, maintained or evolved.',
  se_adjacent:
    'Software Engineering is a substantial part of the paper, but the main contribution belongs to a neighbouring field. Kept only when the share of Software Engineering is substantial, not minor.',
  general_cs:
    'Computer science that involves software but studies something else. Left out.',
  not_se: 'Not computer science, or software used only as a tool in another domain. Left out.',
};

export default function About() {
  return (
    <Layout
      title="How it works"
      description="How DIPT finds, reads, summarises and scores Software Engineering research."
    >
      <div className="prose">
        <h1>How it works</h1>
        <p className="page-sub">
          DIPT watches newly published Software Engineering research, reads
          each paper in full, and summarises it for practitioners. It was built
          for SERL Sweden at Blekinge Institute of Technology.
        </p>

        <h2 className="section-title">What happens to a paper</h2>
        <ol className="steps">
          <li>
            <strong>Found.</strong> New papers are collected from arXiv&apos;s
            Software Engineering category and from the open-access papers of
            fourteen established Software Engineering journals.
          </li>
          <li>
            <strong>Read.</strong> The PDF is downloaded and its text extracted.
          </li>
          <li>
            <strong>Graded for fit.</strong> The full text is graded on how
            close it sits to Software Engineering, and on how much of it is
            Software Engineering. Papers that are not Software Engineering, or
            only touch it, are left out and listed on the{' '}
            <Link href="/selection/">Selection</Link> page with the reason.
          </li>
          <li>
            <strong>Categorised</strong> into up to three topics from a fixed
            Software Engineering taxonomy.
          </li>
          <li>
            <strong>Summarised twice.</strong> A short summary in four fixed
            parts for scanning, and a one-page detailed summary for reading,
            with the paper&apos;s own numbers and stated limitations. Long
            papers are read section by section and the notes are combined, so
            the methodology and results in the middle of a paper are not lost;
            on a very large paper the notes are condensed in rounds first, so
            none of it is dropped. The reference list is skipped.
          </li>
          <li>
            <strong>Scored twice</strong>, for industrial relevance and for
            technology readiness, as described below.
          </li>
          <li>
            <strong>Checked.</strong> A model from a different vendor than the
            summariser checks that the summary is complete and about the
            paper&apos;s topic, and that the relevance score agrees with its
            own rationale. It regenerates what it can and flags the rest for a
            person.
          </li>
        </ol>
        <p>
          Every model runs on the research group&apos;s own machine. No paper
          text is sent to an external AI service. Judgements are made at a
          fixed temperature and seed, so the same paper gives the same result
          when it is processed again.
        </p>

        <h2 className="section-title">The two scores</h2>
        <p>
          <strong>Industrial relevance</strong>, from 1 to 10, estimates how
          much a practitioner should care about the paper. A model answers
          five questions about it, each from 0 to 2: is the problem one teams
          really have, how realistic is the evidence, could a team act on it
          soon, how many teams would benefit, and how cheap is it to adopt.
          The score is the sum, and each paper&apos;s page shows the breakdown.
          It was designed for this project. It is reproducible and
          explainable, but it has not yet been validated against the
          judgement of human experts, so treat it as a sorting aid rather than
          a measurement.
        </p>
        <p>
          <strong>Technology readiness</strong>, from 1 to 9, uses the
          Technology Readiness Level scale from European research funding. It
          describes how mature the work is, not how good it is: an excellent
          paper can be TRL 2. Each assessment quotes the passage it was based
          on, so it can be checked. The{' '}
          <Link href="/scores/">Scores</Link> page compares the two.
        </p>

        <h2 className="section-title" id="trl">
          Technology Readiness Levels
        </h2>
        <p>
          Most research papers sit between 1 and 5. A benchmark evaluation or a
          controlled study with students is TRL 4. Level 6 and above needs real
          users in a real setting.
        </p>
        <table className="ref-table">
          <thead>
            <tr>
              <th>Level</th>
              <th>Name</th>
              <th>What it means for a paper</th>
            </tr>
          </thead>
          <tbody>
            {Object.keys(TRL_LEVELS).map((level) => (
              <tr key={level}>
                <td className="ox-num">{level}</td>
                <td>{TRL_LEVELS[level]}</td>
                <td>{TRL_DETAIL[level]}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <h2 className="section-title" id="grades">
          Software Engineering grades
        </h2>
        <table className="ref-table">
          <tbody>
            {Object.keys(RELEVANCE_CLASSES).map((key) => (
              <tr key={key}>
                <td>{RELEVANCE_CLASSES[key]}</td>
                <td>{GRADE_DETAIL[key]}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <h2 className="section-title">Review states</h2>
        <p>
          <strong>Approved</strong> papers have been through every step.{' '}
          <strong>In review</strong> papers have a summary but have not yet
          been scored and checked, so treat them as drafts.{' '}
          <strong>Flagged</strong> papers failed the automated check and are
          waiting for a person.
        </p>

        <h2 className="section-title">Feedback</h2>
        <p>
          Every paper page has a feedback form. Feedback goes to the research
          group, is read by a person, and is also grouped by a local model to
          make patterns easier to see. That model only proposes. It cannot
          change a paper, a summary or a score.
        </p>
      </div>
    </Layout>
  );
}
