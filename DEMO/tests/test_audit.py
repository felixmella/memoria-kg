"""The labelling sheet: one row per judged decision, nothing for decisions that compared nothing."""

import json

from audit_alignment import _session_loads, rows_from


def span(name, start, given, out):
    return {"name": name, "startTime": start, "input": json.dumps(given),
            "output": json.dumps(out)}


SILVER = "medalla de plata en boxeo en las Olimpiadas de Melbourne"
BRONZE = {"key": "e_b", "name": "medalla de bronce en boxeo en las Olimpiadas de Melbourne",
          "type": "OTHER", "score": 0.948}
OBSERVATIONS = [
    span("align-entity", "2", {"name": SILVER, "type": "OTHER", "sentence": "En dicho certamen…"},
         {"route": "auto", "key": "e_b", "candidates": [BRONZE]}),
    span("align-entity", "1", {"name": "Boxeo", "type": "OTHER", "sentence": "…"},
         {"route": "exact", "key": "e_x", "candidates": []}),
    span("align-predicate", "3", {"raw": "venciendo la candidatura interna de"},
         {"route": "judge:inverse", "key": "p_new", "inverse_of": "p_lose",
          "reason": "inversa", "candidates": [
              {"key": "p_lose", "name": "pierde las elecciones internas ante", "score": 0.717}]}),
    span("align-entity", "4", {"name": "Plan Serena", "type": "EVENT", "sentence": "…"},
         {"route": "judge:new", "key": "e_p", "reason": "un plan, no un lugar", "candidates": [
             {"key": "e_ls", "name": "La Serena, Chile", "type": "PLACE", "score": 0.671}]}),
    span("embed-entity-names", "0", {}, {}),
]


def test_one_row_per_judged_decision_in_order():
    rows = rows_from(OBSERVATIONS, "Doc", {("Doc", "venciendo la candidatura interna de"): "1941…"})
    assert [(r["incoming"], r["decision"], r["candidate"]) for r in rows] == [
        (SILVER, "merged into (no judge)", BRONZE["name"]),
        ("venciendo la candidatura interna de", "inverse of", "pierde las elecciones internas ante"),
        ("Plan Serena", "kept apart from", "La Serena, Chile"),
    ]
    assert rows[1]["sentence"] == "1941…"  # recovered for a span that did not carry it
    assert rows[2]["score"] == 0.671 and all(r["correct"] == "" for r in rows)


def test_a_sessions_loads_are_read_from_its_observations_in_load_order():
    def obs(trace, name, start, root=False):
        return {"traceId": trace, "name": name, "startTime": start, "isRootObservation": root}

    pages = [
        {"data": [obs("t1", "graph-load:Doc B", "2", root=True), obs("t1", "align-entity", "2.1"),
                  obs("t2", "align-entity", "1.1"), obs("t3", "document-graph:Doc C", "0", root=True)],
         "meta": {"cursor": "next"}},
        {"data": [obs("t2", "graph-load:Doc A", "1", root=True),
                  obs("t4", "align-entity", "3.1")],   # still loading: no root yet
         "meta": {}},
    ]
    asked = []

    class Client:
        def get(self, path, params):
            asked.append((path, dict(params)))
            body = pages[len(asked) - 1]

            class Response:
                def raise_for_status(self):
                    pass

                def json(self):
                    return body
            return Response()

    loads = list(_session_loads("build-x", client=Client()))
    # Every page of the session is read, by session, not through the retired trace listing.
    assert [p for p, _ in asked] == ["/api/public/v2/observations"] * 2
    assert all(q["sessionId"] == "build-x" for _, q in asked) and asked[1][1]["cursor"] == "next"
    # The loads only, named by their root and in the order they were loaded, each with all
    # of its observations; an extraction trace and a trace without a root are left out.
    assert [(d, sorted(o["name"] for o in obs_)) for d, obs_ in loads] == [
        ("Doc A", ["align-entity", "graph-load:Doc A"]),
        ("Doc B", ["align-entity", "graph-load:Doc B"]),
    ]
