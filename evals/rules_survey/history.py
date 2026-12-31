"""Do exception clauses arrive after the rule they qualify?

The first survey measured one snapshot: 3.5% of bullet rules state where they stop
holding. A reader asked the obvious follow-up — is that share partly a *timing*
artifact? A rule gets written unconditionally, it produces a wrong answer, and the
boundary is added later as a separate line. A snapshot then sees the boundary
detached from the rule it limits.

So this walks each file's own commit history:

  first version   the earliest commit in which the file exists
  sampled between up to six evenly spaced intermediate versions
  head            the pinned commit used by the first survey

For every exception-shaped bullet present at head, it asks whether that exact
clause was already there in the first version. Clauses that were not are counted
as *late arrivals*: the boundary exists now, but the file shipped without it for
some period, and the lag is measured from the file's own first commit.

Conditions are measured the same way, so the two can be compared: if exceptions
arrive late far more often than conditions do, the missing-boundary problem is a
process problem (nobody writes the boundary until it bites), not a vocabulary
problem.

Usage:
  python evals/rules_survey/history.py            # full corpus, writes history.json
  python evals/rules_survey/history.py --limit 20  # smoke run over 20 files

Every number printed here is reproducible from history.json plus corpus.json.
"""

import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import survey as s

OUT = os.path.dirname(os.path.abspath(__file__))
SAMPLE_INTERMEDIATE = 6
WORKERS = 8
PRINT_LOCK = threading.Lock()


def norm(clause):
    """Compare clauses by wording, not by position or markup."""
    text = re.sub(r"[`*_]", "", clause)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text[:120]


def committed_versions(repo, path):
    """Commit history for one file, oldest first, via REST (one call per file)."""
    history = s.rest(f"/repos/{repo}/commits?path={path}&per_page=100")
    versions = [(item["sha"], item["commit"]["committer"]["date"]) for item in history]
    versions.reverse()
    return versions


def pick(versions):
    """First, head, and up to N evenly spaced commits in between."""
    if len(versions) <= 2:
        return versions
    inner = versions[1:-1]
    step = max(1, len(inner) // SAMPLE_INTERMEDIATE)
    sampled = inner[::step][:SAMPLE_INTERMEDIATE]
    return [versions[0]] + sampled + [versions[-1]]


def clauses(text):
    """Exception/condition clauses as normalised strings, from bullet rules only."""
    bullets = s.bullet_rules(text)
    return {
        "exception": {norm(rule) for rule in bullets if s.EXCEPTION.search(rule)},
        "condition": {norm(rule) for rule in bullets if s.CONDITION.search(rule)},
    }


def same(a, b, floor=0.8):
    """Two clauses are the same rule when they are the same wording, modulo edits.

    Exact string equality would count a reworded exception as a brand new one,
    which inflates every "arrived later" number. difflib is in the standard
    library and this is a bounded corpus, so the cost is acceptable.
    """
    if a == b:
        return True
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a, b).ratio() >= floor


def present(clause, pool):
    return any(same(clause, other) for other in pool)


def lag_days(first_date, later_date):
    import datetime as dt

    def parse(value):
        return dt.datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")

    return (parse(later_date) - parse(first_date)).total_seconds() / 86400.0


def one_file(entry):
    repo, path, pin = entry["repo"], entry["path"], entry["commit"]
    try:
        versions = committed_versions(repo, path)
    except Exception as error:
        return {"repo": repo, "path": path, "error": f"history {error}"}
    if not versions:
        return {"repo": repo, "path": path, "error": "no history"}
    picks = pick(versions)
    if picks[-1][0] != pin:
        picks.append((pin, versions[-1][1]))
    seen = {}
    dates = {}
    try:
        for sha, date in picks:
            text = s.read_pinned(repo, sha, path)
            seen[sha] = clauses(text)
            dates[sha] = date
    except Exception as error:
        return {"repo": repo, "path": path, "error": f"read {error}"}

    first_sha, head_sha = picks[0][0], picks[-1][0]
    if first_sha == head_sha:
        return {
            "repo": repo, "path": path, "versions": len(versions),
            "single_version": True,
            "head_exception": len(seen[head_sha]["exception"]),
            "head_condition": len(seen[head_sha]["condition"]),
        }

    row = {
        "repo": repo, "path": path, "versions": len(versions),
        "sampled": len(picks),
        "first_commit": first_sha, "head_commit": head_sha,
        "first_date": dates[first_sha], "head_date": dates[head_sha],
        "file_age_days": round(lag_days(dates[first_sha], dates[head_sha]), 1),
        "single_version": False,
    }
    for unit in ("exception", "condition"):
        head = seen[head_sha][unit]
        first = seen[first_sha][unit]
        started_here = {clause for clause in head if present(clause, first)}
        lags = []
        for clause in head - started_here:
            for sha, _ in picks[1:]:
                if present(clause, seen[sha][unit]):
                    lags.append(round(lag_days(dates[first_sha], dates[sha]), 1))
                    break
        row[unit] = {
            "head": len(head),
            "at_first": len(started_here),
            "late": len(head - started_here),
            "dropped": sum(1 for clause in first if not present(clause, head)),
            "late_lags": sorted(lags),
        }
    with PRINT_LOCK:
        done.append(1)
        if len(done) % 20 == 0:
            print("progress", len(done), flush=True)
    return row


done = []


def summarise(rows):
    usable = [row for row in rows if not row.get("error") and not row.get("single_version")]
    single = [row for row in rows if row.get("single_version")]
    errors = [row for row in rows if row.get("error")]
    print("files", len(rows), "with history", len(usable), "single-version", len(single),
          "errors", len(errors))
    out = {}
    for unit in ("exception", "condition"):
        head = sum(row[unit]["head"] for row in usable)
        late = sum(row[unit]["late"] for row in usable)
        at_first = sum(row[unit]["at_first"] for row in usable)
        dropped = sum(row[unit]["dropped"] for row in usable)
        lags = sorted(lag for row in usable for lag in row[unit]["late_lags"])
        median = lags[len(lags) // 2] if lags else 0.0
        out[unit] = {
            "head": head, "at_first": at_first, "late": late,
            "late_share": round(late / head, 4) if head else 0.0,
            "dropped": dropped, "late_median_days": median,
            "late_lags": lags,
        }
        print(f"{unit}: at head {head}, present at first version {at_first}, "
              f"arrived later {late} ({late / head:.1%}) , dropped {dropped}, "
              f"median lag {median:.1f} days", flush=True)
    print("files where every exception arrived late:",
          sum(1 for row in usable if row["exception"]["head"] and not row["exception"]["at_first"]))
    return out


def main():
    limit = None
    if "--limit" in sys.argv[1:]:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    corpus = json.load(open(os.path.join(OUT, "corpus.json"), encoding="utf-8"))
    if limit:
        corpus = corpus[:limit]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(one_file, corpus))
    summary = summarise(rows)
    payload = {"summary": summary, "rows": rows}
    with open(os.path.join(OUT, "history.json"), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    print("wrote history.json")


if __name__ == "__main__":
    main()
