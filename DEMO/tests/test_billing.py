"""billing.py: DeepInfra's usage answer read into per-model spend (no network)."""

import billing

USAGE = {"months": [{"period": "2026.11", "total_cost": 24.0, "items": [
    {"model": {"model_name": "deepseek-ai/DeepSeek-V4.1-Flash-1017"}, "pricing_type": "output_tokens",
     "units": 439573, "rate": 2.94e-05, "cost": 13},
    {"model": {"model_name": "deepseek-ai/DeepSeek-V4.1-Flash-1017"}, "pricing_type": "input_tokens",
     "units": 958005, "rate": 9.8e-06, "cost": 9},
    {"model": {"model_name": "zai-org/GLM-5.3-Flash"}, "pricing_type": "output_tokens",
     "units": 60268, "cost": 2},
]}]}


def test_the_usage_answer_is_read_in_dollars_per_model():
    items = billing.rows(USAGE)
    # Units times the rate (cents per unit), not the cost DeepInfra rounds to whole cents...
    assert items[0][:3] == ("deepseek-ai/DeepSeek-V4.1-Flash-1017", "input_tokens", 958005)
    assert round(items[0][3], 4) == 0.0939
    totals = dict(billing.per_model(items))
    assert round(totals["deepseek-ai/DeepSeek-V4.1-Flash-1017"], 3) == 0.223
    # ...and the rounded cost only when the item gives no rate.
    assert round(totals["zai-org/GLM-5.3-Flash"], 3) == 0.02
    # A window's ends are UTC unless they say otherwise.
    assert billing._stamp("2026-11-26T16:00") == billing._stamp("2026-11-26T16:00+00:00")
