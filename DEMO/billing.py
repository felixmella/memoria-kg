"""CLI: DeepInfra's own record of what the account spent, per model (billing API, read-only and
free). This is the figure a run's cost is checked against: in the evaluation the billed sum
matched the runs' recorded costs, so attempts that timed out and "Model busy" refusals were
not charged.

    python billing.py                       # this month, per model, and the balance
    python billing.py 2026.11
    python billing.py --from 2026-11-26T16:00 --to 2026-11-26T17:27   # a window, UTC

The key is read from .env by env.load_env() and never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import List, Tuple

BASE = "https://api.deepinfra.com"


def _get(path: str, key: str) -> dict:
    req = urllib.request.Request(BASE + path, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"_error": e.code, "_body": e.read().decode("utf-8", "replace")[:300]}


def rows(usage: dict) -> List[Tuple[str, str, int, float]]:
    """(model, pricing type, units, USD) for each billed item of the usage answer. DeepInfra
    gives the rate in cents per unit and the cost rounded to whole cents: the dollars are the
    units times the rate, and the rounded cost only when no rate is given."""
    out = []
    for month in usage.get("months", []):
        for it in month["items"]:
            usd = it["units"] * it["rate"] / 100 if it.get("rate") is not None else it["cost"] / 100
            out.append((it["model"]["model_name"], it["pricing_type"], it["units"], usd))
    return sorted(out)


def per_model(items: List[Tuple[str, str, int, float]]) -> List[Tuple[str, float]]:
    totals = {}
    for model, _, _, usd in items:
        totals[model] = totals.get(model, 0.0) + usd
    return sorted(totals.items(), key=lambda kv: -kv[1])


def _stamp(value: str) -> int:
    """Seconds since the epoch of an ISO time, read as UTC when it carries no zone."""
    t = datetime.fromisoformat(value)
    return int((t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp())


def main() -> None:
    from env import load_env

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("month", nargs="?", default=None, help="YYYY.MM; otherwise this month")
    parser.add_argument("--from", dest="start", default=None, help="window start, ISO, UTC")
    parser.add_argument("--to", dest="end", default=None, help="window end, ISO, UTC")
    args = parser.parse_args()
    load_env()
    key = os.environ.get("DEEPINFRA_API_KEY")
    if not key:
        raise SystemExit("DEEPINFRA_API_KEY is not set (see .env.example).")
    start = (str(_stamp(args.start)) if args.start
             else args.month or datetime.now(timezone.utc).strftime("%Y.%m"))
    until = f"&to={_stamp(args.end)}" if args.end else ""
    usage = _get(f"/payment/usage/tokens?from={start}{until}", key)
    if "_error" in usage:
        raise SystemExit(f"usage: {usage}")
    items = rows(usage)
    for model, kind, units, usd in items:
        print(f"  {model[:48]:48} {kind[:14]:14} {units:>14,} units  {usd:8.3f} USD")
    print("per model:")
    for model, usd in per_model(items):
        print(f"  {model[:48]:48} {usd:8.3f} USD")
    print(f"in all: {sum(usd for *_, usd in items):.2f} USD")
    check = _get("/payment/checklist", key)
    if "_error" not in check and check.get("stripe_balance") is not None:
        # stripe_balance is negative for funds; recent is what was used since the last invoice.
        print(f"balance: {-check['stripe_balance'] - (check.get('recent') or 0):.2f} USD")


if __name__ == "__main__":
    main()
