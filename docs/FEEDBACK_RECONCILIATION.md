# Professor feedback, checked against the plan

Written 2026-11-02. Source: the transcribed recording of the final review
meeting with Tony and Michael.

The earlier plan in `PRE_HANDOVER_PLAN.md` was written from a summary of that
meeting. This document checks the plan against the raw transcript. Four of the
five items hold up. One significant ask was missing, and three items need their
scope adjusted.

The transcript is a machine transcription and garbles several words. Where I
read through a garble I say so, so you can correct me.

---

## 1. The five items, confirmed

| Item in the plan | What Tony or Michael actually said | Verdict |
|---|---|---|
| 1, better selection | "you could also have a grade ... is it [core] software engineering, is it normal computer science, that kind of judgment ... at least add a functionality of a check of [the] selection" | Confirmed |
| 2, TRL score | "adding technology readiness scores in addition", and "then we might have two [meaningful] scores ... compare your score ... then you can also benchmark your own score" | Confirmed |
| 3, batch ingest | "you should be able to ingest a bunch of papers and then process them over a longer time, which means you also get the comparative parts of the selection" | Confirmed |
| 4, public page and feedback | "I would also like to be able to publish the actual outputs ... on a webpage ... not everybody has access to the backend", and "we might be able to use an LLM to actually do [a] post check [on] feedback" | Confirmed, scope wider than planned |
| 5, input checking | "anything input what you get, that also needs to be checked that this is correct" | Confirmed, but see 3.3 |

One reading to flag. The transcript says "just look up Dr Ellen and the link
behind it". I read this as "look up the TRL and the link behind it", because
Tony later says plainly "adding technology readiness scores", and because the
transcript elsewhere renders TRL as "crl". TRL fits the description: an old
concept with a canonical published definition you can link to. If Tony meant a
named person or a different model, item 2 needs rewriting, so please check.

## 2. What the plan missed

### 2.1 Tony's complaint is about the search, not only the filter

This is the most important thing the transcript adds. Tony says:

> "half of the papers aren't really relevant for software engineering ... I
> still think manual search today via Google Scholar will give me more software
> engineering relevant results ... I think the [issue] is being able to actually
> properly search, maybe that will solve [it]."

The plan treats this as a filtering problem and answers it with a better
classifier after fetch. A classifier can only improve precision on papers that
were already fetched. If the search brings in the wrong papers, a better filter
throws more of them away and the yield drops. It does not bring in the right
ones.

This matters more than usual here because `fetch` is irreversible by design. A
paper rejected at the gate is never reconsidered, so a weak search is a
permanent loss, not a delay.

**I checked the two live sources and the database, and the cause is specific.**

The system has two working fetchers, and their precision is very different:

- `dipt/sources/arxiv.py` harvests the arXiv set `cs:cs:SE`. That category is
  declared by the authors themselves. A large volume of machine learning work
  self-declares cs.SE because it touches code, and none of it is filtered before
  it reaches the gate.
- `dipt/sources/openalex.py` filters by the ISSN of 14 manually verified
  software engineering journals, including TSE, TOSEM, EMSE, IST and JSS. Every
  result is a software engineering paper by construction.

So the high precision source already exists. The problem is that it is not
reaching the output:

| Source | Papers | Approved |
|---|---|---|
| arxiv | 685 | 30 |
| openalex | 214 | 0 |
| the five historical sources | 94 | 0 |

Every approved paper on the public site comes from the noisy source. The clean
source has produced nothing.

The reason is not the models and not the gate. It is PDF acquisition:

| OpenAlex papers stuck at `no_pdf` | Count |
|---|---|
| OpenAlex returned no PDF link at all | 127 |
| Link present, but the publisher blocks the download (Wiley, ScienceDirect, ACM) | 19 |

The 127 are a query defect rather than a hard limit. The fetcher reads
`primary_location.pdf_url` only. For open access works OpenAlex very often
carries the usable copy at `best_oa_location.pdf_url` or `open_access.oa_url`
instead, and neither is currently requested in the `select` parameter.

**Conclusion.** The cheapest large gain in software engineering relevance is not
a new classifier. It is making the ISSN filtered journal source actually deliver
papers. That is a change to one fetcher, and it feeds the pipeline from a source
where the relevance question is settled before any model sees it.

I propose adding this as item 0, ahead of the other five. It is small, it is
measurable, and it addresses Tony's stated complaint at its cause.

### 2.2 The public page should carry all papers, not just approved ones

The plan extends the website for approved papers. Tony asked for more:

> "you have a published page where all the papers are with all the information
> about the papers including scores"

Today the site publishes the 30 approved papers. Tony wants the corpus and its
scores visible, so that he and Michael can judge the selection itself rather
than only the output of it. That is consistent with the rest of his feedback. He
wants to see what was rejected and why, because that is how he will tell whether
the system is picking the right things.

This turns item 4 from a formatting change into a decision about what is public.
I have not changed it in the plan without asking.

### 2.3 The inclusion and exclusion check should use a second model

Michael's point, which the plan records as a single classifier:

> "why not have a ... it doesn't really matter whichever is best ... to actually
> check if the inclusion exclusion is correct"

This is a second opinion on a decision already made, not a replacement for the
decision. It matches the four vendor rule already in `CLAUDE.md`, where QA runs
on a different model family from the summariser it checks, and where that rule
has already caught a real error. The selection checker should likewise not share
a family with the gate model. Both are currently `qwen3.6:35b-a3b`.

## 3. Smaller corrections to the plan

**3.1 The taxonomy is not in question.** Tony said "I don't see any real issues
with the categories per se ... I think those are fine". The plan does not touch
the taxonomy, which is correct, and the categorisation slide in the deck stands.

**3.2 Batch ingest exists for comparative selection.** The reason Tony wants
volume is "you also get the comparative parts of the selection". You cannot rank
papers against each other until you have a pool. The plan already has
comparative ranking in item 3, so this is confirmed rather than new, but it
should be stated as the purpose rather than as one feature among several.

**3.3 Item 5 is partly a handover document, not only code.** Tony framed input
checking as a future deployment concern: "whoever will take over after you will
have to think about those problems how to make it work in practice". Building
the validation is still right, but whatever is not finished belongs in
`KNOWN_LIMITATIONS.md` rather than counting as a gap in the delivery.

**3.4 The honest position on scoring is the one already being taken.** The
transcript records the admission that the relevance score "we can't defend
because we took it out of our own [head]". That is exactly why Tony wants TRL
next to it. The existing wording in `CLAUDE.md` and in the deck, that scores are
reproducible but not validated, is the right thing to keep saying.

## 4. Actions that are not code

These came out of the meeting and are not in the plan, because they are yours
rather than the system's:

1. Send Tony a formal handover email with Michael copied, covering delivery of
   the machine. Tony asked for this explicitly and it gates everything else.
2. The machine goes to Tony's office. He asked for it to be set up there.
3. Tony and Michael will discuss next steps over the next couple of weeks, and
   Tony raised the possibility of engaging you both again.
4. Tony offered help with your next steps, a CV forward for you and an
   industrial thesis contact for Rakesh.

## 5. What I need before implementing

Unchanged from `PRE_HANDOVER_PLAN.md` section 7, plus:

5. Confirm that "Dr Ellen" means TRL, per section 1 above.
6. Approve adding item 0, the OpenAlex PDF acquisition fix, ahead of the other
   five.
7. Decide whether the public page shows all papers with their scores, per 2.2,
   or only approved papers as originally planned.
