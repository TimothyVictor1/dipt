# DIPT: Everything Explained in Plain English

*A companion to the presentation. Written for you, not for the professors; it
assumes nothing and explains the reasoning behind each slide you asked about.*

*Written in October 2026. Counts and plans below describe the system at that
time; for the current state see [HANDOVER.md](HANDOVER.md) and
[CHANGELOG.md](../CHANGELOG.md).*

---

## Contents

1. [The evidence slide, explained](#1-the-evidence-slide-explained)
2. [Why we chose these models and not others](#2-why-we-chose-these-models-and-not-others)
3. [How much research we actually did, an honest account](#3-how-much-research-we-actually-did-an-honest-account)
4. [The nine defects, explained one by one](#4-the-nine-defects-explained-one-by-one)
5. [The honest assessment slide, explained](#5-the-honest-assessment-slide-explained)
6. [Temperature, seed, JSON mode and XML tags](#6-temperature-seed-json-mode-and-xml-tags)
7. [Questions you may get, and short answers](#7-questions-you-may-get-and-short-answers)

---

## 1. The evidence slide, explained

**The slide titled "The machine, measured", the one with the orange bar chart.**

### What the chart shows

Four models, each asked the same question on the same machine with nothing else
running. The bar is how many **tokens per second** each one produced. A token is
roughly three-quarters of a word, so "74.6 tokens per second" means about 55
words per second.

| Model | Size | Speed |
|---|---|---|
| qwen3.6:35b-a3b | 35 billion parameters (sparse) | **74.6 tok/s** |
| llama3.1:8b | 8 billion | 38.4 tok/s |
| qwen2.5-coder:32b | 32 billion | 10.1 tok/s |
| llama3.1:70b | 70 billion | 4.9 tok/s |

### The thing that looks wrong

Look at the first and second rows. A **35-billion**-parameter model is running
**twice as fast** as an **8-billion**-parameter model. That is backwards from
what anyone expects: bigger models are supposed to be slower.

### Why it happens: the machine is limited by memory speed, not by thinking speed

Here is the mental model. To produce **one** token, the computer must read the
model's parameters out of memory. Not some of them, effectively all the ones
the model uses. So the time to produce a token is roughly:

```
time per token  =  how many gigabytes must be read  ÷  how fast memory can be read
```

Your machine reads memory at roughly **205 gigabytes per second**. That number is
a property of the hardware and you cannot change it.

Now the evidence that this is really what is going on. Take each measured speed
and work backwards to how many GB/s it implies:

| Model | Size on disk | Speed | Implied memory speed |
|---|---|---|---|
| llama3.1:8b | ~4.9 GB | 38.4 tok/s | ~188 GB/s |
| qwen2.5-coder:32b | ~19 GB | 10.1 tok/s | ~192 GB/s |
| llama3.1:70b | ~42 GB | 4.9 tok/s | ~206 GB/s |
| (and a fourth) | | | ~208 GB/s |

**All four land between 188 and 208 GB/s.** Four completely different models,
spanning a nine-times range in size, all pointing at the same number. That is
not a coincidence; it is the signature of a system where memory bandwidth is
the bottleneck.

This is the single strongest technical claim in your deck, because it is a
*prediction that came true four times independently*.

### Why the 35B model breaks the pattern

`qwen3.6:35b-a3b` is a **Mixture-of-Experts** model. The `a3b` in the name means
"**a**ctive **3 b**illion".

Think of it as a panel of specialists rather than one generalist. The model
contains 35 billion parameters in total, but for any given token it only
consults about **3 billion** of them; it picks the relevant specialists and
ignores the rest.

So the computer only has to read ~2.75 GB per token instead of ~22 GB. Do the
arithmetic: 205 ÷ 2.75 ≈ 74 tokens per second. That is exactly what we measured.

**The takeaway for your talk:** *size on disk does not predict speed. What
predicts speed is how much of the model has to be read per token.*

### Why this matters practically

Because of this law, we can **predict how fast a model will be before
downloading it**. That saved us from downloading several 40–70 GB models just to
discover they were too slow. It also justified the one genuinely expensive
decision in the project, using the slow 70B model for summarisation, because
we knew precisely what it would cost us (about three minutes per paper) and
decided the quality was worth it.

### The other two boxes on that slide

- **Three models rejected on evidence**: covered in section 2 below.
- **"Measured, not benchmarked"**: every number on that slide came from your
  machine, running your actual pipeline code, on real papers. None of it is
  copied from a vendor's website.

---

## 2. Why we chose these models and not others

### The short version

Eight models were tried. Four are in production. Each was chosen for a specific
measured reason, not a reputation.

| Stage | Model | Vendor | Why this one |
|---|---|---|---|
| Quality gate | qwen3.6:35b-a3b | Alibaba | Must run on *every* fetched paper, so speed matters enormously. Sparse, so it is the fastest thing we have. It also admitted genuine SE papers correctly, which is the thing that actually matters here. |
| Categorisation | qwen3.6:35b-a3b | Alibaba | The task is "pick from this list of 47", which is a constrained choice rather than open reasoning. Every candidate was about equally accurate, so throughput decided it. It also gave sensibly *graded* confidences (0.98, 0.85, 0.75) rather than flat ones. |
| Summarisation | llama3.1:70b | Meta | Produced the best-written four-part summaries of the eight. This is the one stage judged purely on the quality of its prose. |
| Scoring | deepseek-r1:70b | DeepSeek | A **reasoning** model; it argues its way to a number and we keep the argument. It also actually discriminated between papers instead of giving everything the same score. |
| QA | gemma3:27b | Google | Chosen for *independence* from the Meta summariser it checks, and it immediately justified that by catching a real error. |
| Share post | qwen3.6:35b-a3b | Alibaba | Two to four sentences of plain text. No reasoning needed, so the fast model is the right tool. |

### The three we rejected, and exactly why

**gpt-oss (OpenAI)**: Returned **invalid JSON** under our settings. The
summarisation stage asks for a structured JSON object and parses it. A model
that cannot reliably produce parseable output cannot be used for that stage, no
matter how good its writing is. This is a hard disqualification, not a
preference.

**command-a (Cohere, 111 billion parameters)**: 67.1 GB. It **will not start**
on this machine. Importantly, we did not assume this from the file size; we ran
a bounded load test that gave it 422 seconds to come up, and it did not. Being
able to say "we tested it and it failed" rather than "it looked too big" is the
difference between an assumption and a finding.

**nemotron (NVIDIA)**: This is the most interesting rejection and the best story
in your deck. Nemotron is NVIDIA's model specifically *tuned to be an evaluator*:
judging and scoring things is its advertised purpose. On paper it was the
obvious choice for our scoring stage.

On our data it was the **worst of the eight**:
- At the quality gate it **rejected 2 out of 3 genuine Software Engineering
  papers**, papers that obviously belong in the corpus.
- When scoring, it gave three different papers the **identical score of 7.5**,
  which means it was not really evaluating them at all.

Remember that the quality gate is the one irreversible stage: a rejected paper
is never looked at again. A model that wrongly rejects two-thirds of real papers
would have quietly destroyed the corpus.

**mistral-small (Mistral)**: Not disqualified, just not as good. It flagged the
*right* paper during QA testing but blamed the *wrong artefact*: it said the
summary was at fault when the error was in the score's rationale. For a checker,
correctly diagnosing *what* is broken matters as much as noticing that something
is.

### The one choice that is a rule, not a measurement

QA uses Google's model **because it must not be from the same family as the Meta
model that wrote the summary it is checking.**

The reasoning: models from the same family share training data, tokenisation and
failure modes. If the summariser misreads something in a particular way, a
sibling model is likely to misread it the same way and see nothing wrong. An
independent checker does not share those blind spots.

This is not theory. When we switched QA to Google's model, it found, on its
first pass, that a stored rationale in your live corpus described "**Feature**
Models" for a paper that was about "**Foundation** Models". One word, completely
different meaning. The previous same-family checker had passed over that paper
along with 27 others, flagging nothing at all.

**Be careful how you state this.** One error found is an *existence proof* that
the failure mode is real. It is **not** a measured error rate. If a professor
pushes, concede that immediately; it is a much stronger position than
over-claiming.

### What "model agnostic" means, since the professor asked for it

The system does not depend on any of these four models.

- Every model call in the entire system goes through **one** client class.
- The model used for each of the six stages is a **setting**, not code. An
  operator picks it from a dropdown in the dashboard; it is saved to a config
  file and applies to the next paper.
- Changing a model needs **no code change, no redeploy, no restart**.

That is not a claim we are making; it is literally how we evaluated eight
different models. If a better model is released next month, it is a dropdown
change, and the same evaluation can be re-run against it.

---

## 3. How much research we actually did: an honest account

**You asked how much benchmark-website scraping we did. I need to be straight
with you here, because this is exactly the kind of claim a professor will test.**

### What we did *not* do

We did **not** build a scraper that harvested LLM leaderboards, and we did not do
a systematic survey of benchmark sites. If you say in the room that we scraped
benchmarking websites, and someone asks to see that data, there is nothing to
show. **Please do not claim it.**

### What we actually did

1. **Shortlisting.** Candidate models were drawn from what the local Ollama can
   run, filtered by general knowledge of the major model families: Meta,
   Alibaba, Google, DeepSeek, Mistral, NVIDIA, OpenAI, Cohere. The aim was to
   cover different vendors and different sizes rather than to pick leaderboard
   winners.

2. **The real evaluation, which is the part that counts.** Every candidate was
   run **through the production agents, on real Software Engineering papers from
   your own corpus**. Not a benchmark suite; your actual code path, your actual
   data.

3. **What we measured for each one:** whether its output could be parsed at all;
   whether the quality gate admitted genuine SE papers; whether summaries had
   all four required sections; whether scores varied between papers or collapsed
   to one number; tokens per second on your hardware; and whether the model
   would even load.

4. **The hardware law.** Separately, we measured generation speed across four
   models and established the ~205 GB/s bandwidth ceiling, which let us predict
   speeds without downloading everything.

### Why this is the stronger story anyway

This is important, and I want you to feel confident about it rather than
defensive.

**Benchmark leaderboards would not have helped you here**, and you have the
evidence to prove it. Nemotron is NVIDIA's model built and promoted specifically
for evaluation tasks. Any leaderboard-driven process would have selected it for
your scoring stage. On your data it was the worst of the eight; it rejected
genuine SE papers and gave everything the same score.

So the honest claim is much better than the one you were worried about having to
make:

> "We did not select models from benchmark tables. We ran all eight through the
> real pipeline on real papers, because our task, judging industrial relevance
> of SE research, is not what public benchmarks measure. That process
> disqualified the model with the strongest evaluation reputation, which is
> precisely why we trust it."

That is a *methodology* answer, and it is the kind of answer a research
supervisor respects. "We scraped leaderboards" is a weaker answer even if it
were true.

---

## 4. The nine defects, explained one by one

**The slide titled "What it took to build", the grid of nine boxes.**

These are bugs **we found in our own system by auditing it**, not bugs a user
reported. Each one now has an automated test that fails if the bug ever comes
back. Here is what each actually means.

### The three serious ones (red)

**1. The parser never downloaded a single PDF**

The parser's job is to fetch each paper's PDF and extract the text. To do that it
reads a list of papers from the database, and the database query that fetched
that list **forgot to ask for the `pdf_url` column**.

So every paper arrived at the parser with no PDF address attached. The parser
concluded each one had no PDF available and filed it under `no_pdf`. **199 papers**
ended up there. It looked like the *sources* were failing to provide PDFs. It was
our query.

*Why it matters:* it is a one-word fix with a huge blast radius, and it was
completely invisible: nothing crashed, no error appeared. The system reported
success while doing nothing.

**2. A stage could fail completely and still report success**

If the pipeline processed 15 papers and **all 15 failed**, the program still
exited with status code 0, the code that means "everything is fine".

*Why it matters:* the automatic scheduler decides whether a run worked by looking
at that number. So a night where the AI service was down entirely would be
recorded as a perfectly successful run, and nobody would investigate. We added a
rule: if a stage had work to do and completed none of it, it must report failure.

*(This is exactly the guard that made your Schedule page show red; it was the
safety net doing its job, not a breakage.)*

**3. No time limit on any AI model call**

There was no timeout. One run **hung for 18 minutes with the processor doing
nothing**, waiting forever for a model that was never going to answer.

*Why it matters:* an unattended overnight run could hang indefinitely and silently
do nothing. We added a 900-second (15-minute) ceiling in the one place all model
calls go through, so a wedged model fails cleanly instead of hanging forever.

### The four moderate ones (amber)

**4. A database password with a space or quote broke the connection**

The database connection string is built by joining settings together. Special
characters in the password (a space, an apostrophe, a backslash) were not
escaped, so the resulting string was malformed.

*Why it matters:* it fails confusingly (it looks like wrong credentials), and in
the general category it is the same shape of mistake that causes injection
vulnerabilities. Now escaped properly.

**5. The arXiv feed could be used to crash the system**

arXiv sends data as XML. XML has a feature where a document can define
shorthand abbreviations that expand into longer text, and those can be nested so
that a small file expands into gigabytes of memory. It is a classic
denial-of-service attack known as "billion laughs".

We confirmed our parser was **actually vulnerable** to this. It now refuses any
XML document that tries to define such things.

*Why it matters:* this is a real security issue, and we found it ourselves rather
than waiting for it to happen.

**6. Our own library upgrade broke model detection**

We upgraded the Ollama client library (for an unrelated reason). The new version
returns the list of installed models in a slightly different shape. Our code read
the old shape, so it concluded **no models were installed at all**.

*Why it matters:* it is an honest illustration that upgrading a dependency is a
change that needs testing. The fix handles all three shapes the library can
return.

**7. Cutting the output limit starved the reasoning model** *(my mistake)*

Each model call has a cap on how many tokens it may produce. I reduced the
scoring stage's cap from 2500 to 800, reasoning that a score and a one-sentence
rationale do not need 2500 tokens.

That broke it. `deepseek-r1` is a **reasoning** model; it spends most of its
budget "thinking out loud" before producing its answer. Cutting the ceiling meant
it ran out of budget mid-thought and never reached its conclusion.

*The lesson, which is worth saying aloud:* `num_predict` is a **ceiling, not a
target**. A model that answers in 150 tokens and stops costs nothing extra under a
high cap. Reverted to 2500.

### The two minor ones (grey)

**8. The stop button only worked on Windows**: the dashboard's "stop this run"
used a Windows-only method of killing a process. Now it handles both Windows and
Linux/Mac, and kills the whole process tree rather than just the parent.

**9. The dashboard crashed reading a run's result**: when reading the last line
of a log file to find the exit code, a safety check examined the wrong part of
the list, so an unusual log file crashed the page instead of being handled.

### How to present this slide

The point is not "we had nine bugs". The point is **"we went looking for them"**.
Two of these (7 and 6) were mistakes made during this work and corrected; I
would leave them in rather than hide them, because a list that contains only
other people's mistakes looks curated.

---

## 5. The honest assessment slide, explained

**The slide with a green column and an orange column.**

This slide exists for a strategic reason: **you want to raise the weaknesses
yourself rather than have a professor extract them from you.** Volunteering a
limitation reads as confidence; being caught hiding one reads as the opposite.

### The green column: what we can actually defend

| Claim | What it means |
|---|---|
| Runs end to end, unattended, no cloud | The whole chain runs by itself on your machine. Nothing is sent anywhere. |
| Judgements are **reproducible** | Run the same paper twice, get the identical score. See section 6 for how. |
| Every judgement has **provenance** | For each result we store which model, which version of the prompt, which settings produced it. You can always answer "where did this number come from?" |
| Model choices are **measured** | On your hardware, through your code, on real papers. |
| An independent checker caught a real error | The Feature/Foundation Models catch. |
| Nine defects found by self-audit | Each with a test preventing its return. |

### The orange column: what we cannot yet claim

This is the part you asked about, and it is the more important column.

**1. The relevance score is reproducible but NOT validated. This is the biggest
gap in the project.**

Here is the distinction, and it is the single most important idea on the slide:

- **Reproducible** means: ask the same question twice, get the same answer.
  We have this. The score is stable.
- **Validated** means: the answer is *correct*: it agrees with what a human
  expert would say.
  **We have not shown this.**

A broken thermometer that always reads 20°C is perfectly reproducible and
completely wrong. Right now we know our scoring is consistent. We have not yet
shown it is *right*.

**2. The scores cluster in a narrow band.** All 28 scores fall between 5.0 and 7.0,
with a standard deviation of 0.47, meaning nearly all scores sit within half a
point of the average. Twenty-eight scores in a narrow band is too few, and too
tightly packed, to say anything confident about how the system discriminates.

**3. Zero QA flags is ambiguous, and we say so.** QA has never flagged a paper for
human review. That could mean the corpus is genuinely clean. It could also mean
the checker is too lenient and is passing things it should catch. **We currently
cannot tell those two apart**, and admitting that is much stronger than claiming
the first one.

**4. Only 28 of 749 papers have been all the way through.** This is honest but not
damaging: the rest is compute time, not missing capability. The pipeline works;
it just has not been run over the whole backlog yet.

**5. No head-to-head comparison between the four models on identical papers.** We
chose each model on evidence, but we have not run all four over the same set and
compared them systematically.

### The three next steps

1. **Validate the score.** Take about 40 papers, have a human (ideally the
   professor, or you) score them by hand without seeing the model's answer, then
   measure agreement using **Krippendorff's alpha**, a standard statistic for
   "how much do two raters agree, beyond what you would expect by chance". This
   is the step that turns DIPT from *a system that works* into *a result worth
   publishing*.

2. **Clear the backlog**: re-parse the 199 held papers and run the ~481 parsed
   ones through the AI stages.

3. **Test whether QA actually catches things**: deliberately introduce known
   errors into summaries and measure what fraction the checker finds. That
   resolves the ambiguity in point 3 above.

### What to say if asked "so does the score actually work?"

> "It is reproducible and the rationale is stored with every score, so it is
> auditable. It is not yet validated against expert judgement; that is the next
> piece of work, about forty hand-scored papers reported as Krippendorff's alpha.
> I would not claim the number is correct until that is done."

That answer will earn you more credit than any claim you could make instead.

---

## 6. Temperature, seed, JSON mode and XML tags

These four settings are what make the system's output trustworthy rather than
random. They come up on the "agents in detail" and "honest assessment" slides.

### Temperature: how much the model is allowed to improvise

When a language model writes, it does not pick one definite next word. It works
out probabilities for many possible next words and then chooses one.
**Temperature** controls how adventurously it chooses.

- **Temperature 0**: always take the most likely word. The model behaves
  deterministically and gives the same answer every time.
- **Temperature 0.6–1.0**: sometimes pick a less likely word. More varied, more
  natural-sounding, different every time.

**What we use and why:**

| Stage | Temperature | Reason |
|---|---|---|
| Summarisation | **0.0** | We want the same paper to produce the same summary. This is a factual task, not a creative one. |
| Scoring | **0.0** | A score that changed each time you ran it would be indefensible. |
| Share post | **0.6** | The only stage above zero. It writes a social media post in the professor's voice, and a deterministic voice reads stiff and mechanical. Variety is desirable here. |

### Seed: making "random" repeatable

Even at temperature 0, there is some randomness deep in the machinery. A **seed**
is a fixed starting number for that randomness. Give the same seed and the random
choices come out identical every time.

We use the seed **20260101** everywhere it matters.

**Temperature 0 + a fixed seed = the same input always produces the same output.**

That is the whole basis of the "reproducible" claim on your honest-assessment
slide. If a professor asks "how do I know this score is not just luck?", the
answer is: run it again, you will get the identical number, and here is the seed
that guarantees it.

### JSON mode: forcing the output into a fixed shape

JSON is a strict format for structured data. It looks like this:

```json
{
  "research_problem": "...",
  "methodology": "...",
  "key_findings": "...",
  "industrial_implications": "..."
}
```

Ollama has a **JSON mode** that constrains the model so it can only produce
valid JSON. It is not a request in the prompt; it is enforced while the model
generates, so malformed output is not possible.

**Why we use it for summarisation:** we need exactly four named sections, every
time, so papers can be compared side by side. Without it, a local model might
write "Here is my summary:" then a paragraph, then "Hope this helps!", and we
would be writing fragile text-parsing code to dig the four parts out. With JSON
mode, the structure is guaranteed.

### XML tags: a more forgiving alternative, used for categorisation

Categorisation asks the model for XML instead:

```xml
<categories>
  <category>
    <name>Software Testing</name>
    <confidence>0.95</confidence>
  </category>
</categories>
```

**Why a different format for a different stage?** Because the two stages have
different needs.

Summarisation needs **four long blocks of prose** in fixed slots; JSON handles
that cleanly and JSON mode guarantees it.

Categorisation needs **a short repeating list** of name/confidence pairs. XML
tags are easy for a model to produce and, crucially, easy to extract with simple
pattern-matching **even when the model gets the format slightly wrong**.

And that last point is the real reason. Models often produce *almost*-valid XML:
a stray closing tag, a sentence of chat before the data, a code fence wrapped
around it. A strict XML parser would reject the entire response and **the paper
would fail**. We use tolerant pattern matching that pulls out just the names and
confidences and ignores the mess around them.

**Is that risky?** No, and this is the key design point: because the result is
then checked against the fixed list of 47 real categories anyway, being
forgiving about the *format* costs nothing. A made-up category gets rejected at
the validation step regardless of how neatly it was formatted.

### The principle underneath all four

> **The prompt asks. The code enforces.**

We never trust the model to follow instructions. We ask it politely in the
prompt, and then we verify in code:

- Asked for 1–3 categories → the code keeps at most 3.
- Asked for confidence ≥ 0.5 → the code discards anything lower.
- Asked for exact category names → the code checks every name against the real
  list and throws away anything that does not match.
- Asked for a score between 1 and 10 → the code range-checks it.

This is the difference between a demo and a system you can defend.

---

## 7. Questions you may get, and short answers

**"Why not just use ChatGPT or Claude?"**
The requirement was no cloud, no cost, no paper text leaving the machine. That
ruled out every hosted model from the start. Everything else in the project
follows from that one constraint.

**"Isn't a local model much worse?"**
For this task, the constraint is not raw intelligence; it is reading a paper and
filling in a fixed structure. We tested eight local models and the best of them
do that reliably. We also test every output with a second, independent model.

**"How do you know the score is right?"**
We do not yet. It is reproducible and every score carries a written rationale, so
it is auditable. Validating it against expert judgement is the next piece of
work: about 40 hand-scored papers, reported as Krippendorff's alpha.

**"What if the AI hallucinates a category?"**
It gets rejected. Every category name is checked against the fixed list of 47.
This has actually happened: a model returned "Software Engineering for
Robotics"; the real name is "Robotics Software Engineering", so the label was
thrown away.

**"What happens if you run the pipeline twice?"**
Nothing breaks. Summaries and scores are unique per paper in the database, so a
re-run replaces the row rather than creating a duplicate. Category assignments
update their confidence instead of duplicating. The whole pipeline is
restartable by design.

**"What if the machine crashes mid-run?"**
Nothing is lost. Each paper's progress is recorded in a single status column, so
the next run picks up exactly where it stopped.

**"Why four different vendors, isn't that harder to maintain?"**
Yes, and we accepted that cost. The checker must not share the blind spots of the
model it is checking. When we moved QA to a different vendor it immediately found
a real error that the same-family checker had missed across 28 papers.

**"Are you locked into these models?"**
No. Every model is a setting, changeable from the dashboard with no code change.
That is how we evaluated eight of them.

**"Why did the scheduler show failed runs?"**
Because of a rule we added deliberately: a stage that processes papers and
completes none of them must report failure rather than silently reporting
success. One cycle hit a model timeout on a cold start, the other had a
categorisation batch return nothing. Both were caught loudly, which is the
intended behaviour.
