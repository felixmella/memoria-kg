"""langfuse_report.py: what it counts from observations (no network)."""

import langfuse_report as lr


def gen(name, start, end, level="DEFAULT", output=0, reasoning=0, message=None):
    return {"type": "GENERATION", "name": name, "startTime": start, "endTime": end, "level": level,
            "statusMessage": message, "usageDetails": {"output": output, "output_reasoning_tokens": reasoning}}


CALLS = [
    gen("entity-judge", "2026-11-26T16:02:00Z", "2026-11-26T16:02:10Z", output=80),
    gen("entity-judge", "2026-11-26T16:03:00Z", "2026-11-26T16:04:00Z", output=90),
    gen("predicate-judge", "2026-11-26T16:12:00Z", "2026-11-26T16:12:05Z", level="ERROR",
        message="Error code: 429 - Model busy, retry later"),
    gen("statements-0-9", "2026-11-26T16:12:00Z", "2026-11-26T16:16:00Z", output=900, reasoning=2700),
    {"type": "SPAN", "name": "graph-load:Doc", "startTime": "2026-11-26T16:01:00Z"},
]


def test_calls_are_summed_by_name_and_by_bucket():
    s = lr.call_summary(CALLS, names=["entity-judge", "predicate-judge"])
    assert s["entity-judge"]["calls"] == 2 and s["entity-judge"]["max"] == 60.0
    # A judge call longer than the aligner's timeout was retried: it is counted.
    assert s["entity-judge"]["over_timeout"] == 1
    assert s["predicate-judge"]["errors"] == 1
    assert "Model busy" in next(iter(s["predicate-judge"]["messages"]))
    buckets = lr.call_summary(CALLS, names=["entity-judge", "predicate-judge"], every=10)
    assert list(buckets) == ["16:00 entity-judge", "16:10 predicate-judge"]


def test_reasoning_is_counted_apart_from_the_answer():
    assert lr.reasoning_totals(CALLS) == {"answer": 1070, "reasoning": 2700, "failed": 1}
    assert lr._utc("2026-11-26T16:00") == "2026-11-26T16:00:00Z"
