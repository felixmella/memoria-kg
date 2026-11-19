"""The corpus batch: selection, budget, resume, and stopping on systemic failures.

The extractor is a stand-in that returns a fixed document; nothing calls a model.
"""

import json
from collections import Counter
from types import SimpleNamespace

from batch import DEFAULT_RATE, Ledger, existing_outputs, run_batch, select


def site(aid, chars=1000, chrono=0):
    return {"article_id": aid, "stem": f"site {aid}", "title": f"Site {aid}",
            "url": f"https://example.org/{aid}", "narrative_chars": chars,
            "chronology_chars": chrono,
            "files": {"narrative": f"site {aid}.txt"} if chars else {}}


class FakeDoc:
    def __init__(self, cost=0.001, statements=3, failures=0):
        self.statements = [object()] * statements
        self.inventory = [object()] * 2
        self.run = SimpleNamespace(failures=[SimpleNamespace(step="inventory",
                                                             error="api_error",
                                                             detail="402 balance")] * failures)
        self._cost = cost

    def model_dump(self, mode="json"):
        return {"run": {"calls": [{"cost": self._cost}]}, "statements": len(self.statements)}


def quiet(_):
    pass


def test_selection_is_reproducible_and_skips_empty_minisites():
    sites = [site(i) for i in range(1, 21)] + [site(99, chars=0)]
    a = select(sites, sample=5, seed=3)
    assert a == select(sites, sample=5, seed=3)
    assert a != select(sites, sample=5, seed=4)
    assert all(s["article_id"] != 99 for s in select(sites))
    assert [s["article_id"] for s in select(sites, ids=[2, 4])] == [2, 4]
    assert len(select(sites, max_chars=999)) == 0


def test_budget_stops_before_a_minisite_that_would_exceed_it(tmp_path):
    todo = [site(i, chars=100_000) for i in range(5)]  # 0.15 USD each at the default rate
    ledger = Ledger(budget=0.35)
    counts = run_batch(todo, lambda r: FakeDoc(cost=0.15), tmp_path, ledger, log=quiet)
    assert counts["written"] == 2 and counts["stop"] == "budget"
    assert counts["not_started"] == 3
    assert round(ledger.spent, 2) == 0.30


def test_rate_is_learned_once_enough_has_been_measured():
    ledger = Ledger(budget=1.0)
    assert ledger.rate == DEFAULT_RATE
    ledger.settle("a", cost=0.01, chars=100_000)  # 0.1 per million
    assert ledger.rate == 1e-7


def test_resume_skips_what_is_written_and_journals_every_minisite(tmp_path):
    todo = [site(i) for i in range(3)]
    run_batch(todo, lambda r: FakeDoc(), tmp_path, Ledger(budget=1.0), log=quiet)
    assert set(existing_outputs(tmp_path)) == {"site 0", "site 1", "site 2"}
    lines = (tmp_path / "batch.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(l)["statements"] for l in lines] == [3, 3, 3]


def test_minisites_failing_entirely_are_not_written_and_three_in_a_row_stop(tmp_path):
    todo = [site(i) for i in range(6)]
    counts = run_batch(todo, lambda r: FakeDoc(cost=0.0, statements=0, failures=1), tmp_path,
                       Ledger(budget=1.0), workers=1, log=quiet)
    assert counts["written"] == 0 and counts["failed"] == 3 and counts["stop"] == "systemic"
    assert existing_outputs(tmp_path) == {}
    errors = [json.loads(l) for l in (tmp_path / "batch.jsonl").read_text().splitlines()]
    assert all("402 balance" in e["error"] for e in errors)


def test_an_exception_in_one_minisite_does_not_stop_the_others(tmp_path):
    def extract(record):
        if record["article_id"] == 1:
            raise ValueError("unexpected answer")
        return FakeDoc()

    counts = run_batch([site(i) for i in range(4)], extract, tmp_path, Ledger(budget=1.0),
                       workers=2, log=quiet)
    assert counts["written"] == 3 and counts["failed"] == 1 and counts["stop"] is None


def test_a_connected_set_grows_along_the_editors_links():
    from batch import connected

    sites = [site(i) for i in (1, 2, 3, 4, 5)]
    link = lambda t, kind="ut": {"start": 0, "end": 1, "text": "x", "kind": kind, "target": t}
    links = {"1": {"narrative": [link(2), link(3)]},
             "2": {"narrative": [link(3)]},
             "4": {"narrative": [link(5)]},          # not reachable from 1
             "5": {"narrative": [link(1, "ui")]}}    # an article link joins nothing
    # From 1: 2 and 3 tie at one link each (2 first by id); then 3 has two links to the set.
    assert [s["article_id"] for s in connected(sites, links, [1], 3)] == [1, 2, 3]
    assert [s["article_id"] for s in connected(sites, links, [1], 5)] == [1, 2, 3]


def test_a_minisite_the_endpoint_stopped_serving_is_not_written(tmp_path):
    # Its first calls answered, then the balance ran out: what it has is not its extraction.
    def extract(record):
        doc = FakeDoc(statements=5)
        doc.run.failures = [SimpleNamespace(
            step="statements", error="api_error",
            detail="APIStatusError: Error code: 402 - insufficient balance")]
        return doc

    counts = run_batch([site(1)], extract, tmp_path, Ledger(budget=1.0), log=quiet)
    assert counts["written"] == 0 and counts["failed"] == 1
    assert existing_outputs(tmp_path) == {}
    [entry] = [json.loads(l) for l in (tmp_path / "batch.jsonl").read_text().splitlines()]
    assert "402" in entry["error"] and entry["statements"] == 5


def test_a_busy_model_puts_the_minisite_back_and_does_not_stop_the_batch(tmp_path):
    calls = Counter()

    def extract(record):
        calls[record["article_id"]] += 1
        doc = FakeDoc()
        if calls[record["article_id"]] == 1:   # every first attempt: "model busy"
            doc.run.failures = [SimpleNamespace(
                step="inventory", error="api_error",
                detail="RateLimitError: Error code: 429 - Model busy, retry later")]
        return doc

    counts = run_batch([site(i) for i in range(4)], extract, tmp_path, Ledger(budget=1.0),
                       workers=2, log=quiet, cooldown=0.0)
    assert counts["written"] == 4 and counts["failed"] == 0 and counts["stop"] is None
    assert counts["requeued"] == 4 and set(calls.values()) == {2}


def test_a_minisite_busy_every_time_is_given_up_after_its_retries(tmp_path):
    from batch import RATE_LIMIT_RETRIES

    def extract(record):
        doc = FakeDoc()
        doc.run.failures = [SimpleNamespace(step="inventory", error="api_error",
                                            detail="RateLimitError: Error code: 429")]
        return doc

    counts = run_batch([site(1)], extract, tmp_path, Ledger(budget=1.0), log=quiet,
                       cooldown=0.0)
    assert counts["requeued"] == RATE_LIMIT_RETRIES and counts["failed"] == 1
    assert counts["written"] == 0 and counts["stop"] is None
