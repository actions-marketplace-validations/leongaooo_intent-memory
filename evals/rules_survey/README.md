# How often do agent rule files say where the rule stops holding?

A measurement of 228 root rule files (`AGENTS.md` / `CLAUDE.md`) from 167
repositories with at least 500 stars. Every file is pinned to the HEAD commit it
was read at, so the numbers below can be recomputed without a token and without
depending on what those repos do next.

Run it again:

```bash
python evals/rules_survey/survey.py            # re-measure the pinned corpus
python evals/rules_survey/survey.py --discover # rebuild corpus.json from scratch
```

`survey.py` re-pins each file to the current HEAD, so a re-run measures the same
project list against newer commits. `measure.py` reads the pins already stored in
`corpus.json`, which is what makes a historical number reproducible.

## The headline

Rules are written with a **condition** far more often than with an **exception**.
Out of 7 079 stated rules, a fifth say *when* they apply, and about one in
twenty-eight says *where they stop applying*.

| unit | rules | condition | exception | reason | limit | limit with exception |
| --- | --- | --- | --- | --- | --- | --- |
| bullets | 7 079 | 1 854 (26.2%) | 251 (3.5%) | 134 (1.9%) | 173 (2.4%) | 15 (8.7%) |
| sentences | 19 806 | 3 813 (19.3%) | 424 (2.1%) | 294 (1.5%) | 275 (1.4%) | 8 (2.9%) |

Median rules per file: 16 (bullets), 44 (sentences). 52 of the 228 files contain
no countable rule at all.

The gap survives the choice of unit, which is the point of running both: splitting
into sentences lowers every share but does not change the shape. A rule file
written to steer an agent says *when* five to twelve times for every time it says
*unless*.

## Why the number is not a vocabulary artefact

The exception vocabulary is deliberately narrow (`unless`, `except`, `only when`,
`only for`, `other than`, `does not apply`, `除非`, `例外`, `除此之外`, `不适用`, …).
A second, much wider pattern (`only if`, `provided that`, `special case`,
`exemption`, `override`, `waive`, `特例`, `豁免`, …) adds 115 further bullet hits
that the narrow pattern missed. Even counting every one of them as a real
exception clause, the share reaches 366 / 7 079 = **5.2%**. The conclusion is
bounded, not assumed: the true share sits between 3.5% and 5.2%.

Limits are worse than exceptions. 173 rules carry a number with a unit or an
explicit ceiling; only 15 of them (8.7%) also say when that number does not apply.
A threshold without a stated boundary is the kind of rule that gets quoted back at
an agent months later in a situation nobody wrote down.

## What the counts do and do not claim

- They count *stated* exceptions. A rule file that encodes its boundary in prose
  elsewhere in the file is counted once, at the rule.
- `AGENTS.md` is not the only place boundary knowledge lives: review comments,
  issue templates and tests carry it too. This measures the file an agent is told
  to read first.
- A low share is not a moral failure. Most rules genuinely are unconditional. The
  question this survey answers is whether the file records the cases its own
  author already knows are exceptions — the ones that later arrive as a revert.
- Stars are a proxy for "a rule file someone else relies on", not for quality.

## Do exception clauses arrive after the rule they qualify?

A reader of the first write-up asked the obvious question: a snapshot shows the
boundary detached from the rule it limits — but is that *timing*? A rule gets
written unconditionally, it produces a wrong answer, and the boundary is added
later as a separate line. If that is the mechanism, part of the 3.5% is a
snapshot artifact.

`history.py` walks each file's own commit history to answer it: the first version
of the file, up to six evenly spaced intermediate versions, and the pinned head.
For every exception-shaped bullet present at head, it asks whether that clause
was already there in the first version (matching on wording, with a 0.8
similarity floor so a reworded clause is not counted as a new one).

| | at head | present in the file's first version | arrived later | median lag |
| --- | --- | --- | --- | --- |
| exception clauses | 242 | 40 (16.5%) | 202 (83.5%) | 199 days |
| condition clauses | 1 742 | 494 (28.4%) | 1 248 (71.6%) | 188 days |

218 of the 228 files have a usable history; 10 could not be read (renamed paths,
history endpoints that 404). In 54 files *every* exception clause present today
arrived after the file was first written.

Read honestly, this mostly confirms the reader's suspicion and only partly
separates the two cases:

- Most boundary clauses are late. Four out of five exception clauses in these
  files were not there when the file was created.
- Exceptions are born late **more often than conditions**: 16.5% of today's
  exception clauses were present in the first version, against 28.4% of
  conditions. A condition tends to be written with the rule; a boundary tends to
  arrive after the rule misbehaved.
- The lag is not where the difference is: both units show a similar median
  (199 vs 188 days). What differs is the starting point, not the speed.
- Growth confounds every "arrived later" number: a file that keeps growing will
  have most of its clauses arrive later. The comparison that survives that
  confound is exception-versus-condition, measured the same way on the same files.
- 87 exception clauses that existed in a first version are gone at head; these
  files are rewritten, not appended to. That also means a reworded clause is only
  a near miss away from counting as "new", which is why the 0.8 floor exists and
  why the numbers are pinned in `history.json`.

Reproduce: `python evals/rules_survey/history.py` (one REST call per file for the
commit list, raw reads for the versions; no token spend beyond that).

## Files

- `survey.py` — discovery (star list + code search), pinning, both extractions, report
- `measure.py` — re-measure the pinned corpus without moving any pin
- `history.py` — walk each file's commit history to date its exception clauses
- `corpus.json` — repo, path, stars, HEAD commit, size for all 228 files
- `rows.json` — per-file counts for both units, plus up to four exception samples
- `history.json` — per-file first/head versions, clause counts by first appearance

Regexes, thresholds and the ≥500-star cutoff live in `survey.py`; nothing else in
the repository depends on this directory, and `evals/test_rules_survey.py` fails
if the numbers in this file drift from `rows.json`.
