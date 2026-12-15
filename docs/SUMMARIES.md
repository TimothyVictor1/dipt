# How papers are summarised

Every paper with full text gets two summaries, for two different moments:

| | Short summary | Detailed summary |
|---|---|---|
| For | Scanning a list: is this paper worth opening? | Reading one paper in depth without reading all of it |
| Length | Four parts of two to three sentences | About one page, 600 to 900 words |
| Parts | Research problem, methodology, key findings, industrial implications | Overview, background and problem, approach, study design and data, results, limitations, practical takeaways |
| Stage | `summarise` (moves the paper to `summarised`) | `detail` (its own table, never changes a status) |
| Checked by QA | Yes | No |
| Website | Paper page, "Short" | Paper page, "Detailed (one page)" |

Both describe the paper only. The detailed summary carries no score, no rating
and no opinion; the scores are separate. Measured on 14 December 2026, on this
machine.

## Reading the whole paper, however long

Neither summary reads an excerpt. The reference list is cut, and the body is
split into sections of up to 20,000 characters on its headings.

- **A body up to 40,000 characters** (most conference papers) is given to the
  model whole, and the detailed summary is written from the text itself.
- **Anything longer** is read section by section. Each section leaves notes:
  the specifics, every number, the stated limitations. The summary is written
  from the notes of every section, in order.
- **A very large paper** (a thesis, a long report, a survey of a hundred
  pages) can leave more notes than one model call holds. Ollama does not
  refuse an over-long prompt: it silently drops the beginning, which is
  usually the problem statement and the method. So when the notes are longer
  than about 36,000 characters, they are first condensed in rounds, in
  document order, keeping every number and named result, until they fit.
  Nothing is cut to make room. This applies to both summaries
  (`dipt/agents/note_reducer.py`).

A paper with no extracted text (no open PDF) gets the short summary from its
abstract and no detailed summary: a page written from an abstract would be
padding or invention. Upload the PDF from the dashboard (Add a paper) to fix
that.

## Measured

On real papers from the database, nothing saved:

| Paper | Body | How it was read | Share read | Words | Time |
|---|---:|---|---:|---:|---:|
| 953, lightweight vulnerability detection | 17,751 chars | whole, one call | 100% | 816 | 49 s |
| 946, tool-schema compilation for LLM agents | 53,514 chars | 3 sections | 100% | 706 | 147 s |
| 1895, a long report on LGPD compliance (in Portuguese) | 422,198 chars | 22 sections | 100% | 800 | 170 s |
| 1895 again, notes limit forced down to 12,000 chars | 422,198 chars | 22 sections, 1 condensing round | 100% | 769 | 223 s |

The last row forces the condensing step that a paper several times larger
would need, to show it works on the real model: one round took the notes to
6,500 characters, and the summary still covered every part of the paper.

## Choosing the model

Paper 953 was summarised by both candidate writers:

| Model | Vendor | Time | Words | Reading |
|---|---|---:|---:|---|
| `qwen3.6:35b-a3b` | Alibaba | 49 s | 816 | Specific: every result with its number, the timing figures, each threat to validity |
| `llama3.1:70b` | Meta | 252 s | 534 | Correct, but thinner and more generic |

`qwen3.6:35b-a3b` writes the detailed summary: it is the more complete page,
and five times faster, which matters for a backlog of a thousand papers. The
section notes are taken by the per-section summarisation model, the same
`qwen3.6:35b-a3b`. The detailed summary is not a checker, so the rule that a
checker must not share a vendor with what it checks does not apply. Change
the model in the dashboard (Settings, Agent models, "Detailed summary") or
with `MODEL_DETAIL` in `.env`.

## Checked against the papers

On 15 December 2026, four published detailed summaries, chosen by paper
length from short to long (papers 953, 1054, 1076, 1029), were checked
against the papers' own text:

- **Every number is in the paper.** All 51 numbers across the four summaries
  appear in the extracted text; none was invented.
- **The numbers belong to the right claims.** Paper 1076 (TestPrune) was read
  line by line against the paper: the 1,000-fold smaller test suite, 52
  seconds against nearly 24 minutes, precision 0.63 and recall 0.71, the
  6.2 to 9.0% and 9.4 to 12.9% improvements, and the $0.02 and $0.05 cost
  are each stated in the paper for the same claim. The limitations match the
  paper's threats to validity.

- **Across all 128 published summaries, no number is invented.** The number
  check (`python -m scripts.check_detailed_summaries`) compared every
  number with the paper text and flagged 8 summaries; every one was traced:
  a rounding the summary says it makes ("over 13,000" for 13,602 issues,
  "over 160" for 161.04), a thousands separator split by PDF extraction
  ("50, 354"), a ratio given as a percentage (0.9286 as 92.86%), or "62.2 k"
  written out as 62,200. The checker now handles the separator and the
  percentage; it still flags roundings, which a person dismisses at a
  glance.

This was a check by the developers, not by Software Engineering experts. It
shows the summaries are faithful to the text, not that a specialist would
find them complete.

## Limits

- The detailed summary is not checked by QA. QA reads the short summary and
  the score. A page that misreads the paper would reach the website. It is
  written at temperature 0 from the paper's own text, and told to use only
  what the text states; four were checked by hand (above), not all.
- An answer shorter than 300 words, or missing a heading, is refused rather
  than published, and the paper is tried again next cycle. Because the model
  is seeded, a refused paper tends to be refused again.
- Text extraction from PDF is plain text: tables and figures arrive as loose
  numbers, and a figure's content is lost. The summaries cannot report what
  extraction did not capture.
