"""Temporal normalization at extraction time, and conversion to queryable intervals."""

from datetime import date

import pytest

from extraction.schema import (
    TemporalInfo,
    TemporalKind,
    normalize_temporal,
    temporal_interval,
)


def info(value, kind):
    return TemporalInfo(value=value, kind=TemporalKind(kind), explicit=True, raw_mention=None)


@pytest.mark.parametrize("value,kind,start,end,precision", [
    ("1833", "year", date(1833, 1, 1), date(1833, 12, 31), "year"),
    ("1833-09", "date", date(1833, 9, 1), date(1833, 9, 30), "month"),
    ("1888-02", "date", date(1888, 2, 1), date(1888, 2, 29), "month"),
    ("1833-09-11", "date", date(1833, 9, 11), date(1833, 9, 11), "day"),
    ("XIX", "century", date(1800, 1, 1), date(1899, 12, 31), "century"),
    ("1887/1888", "period", date(1887, 1, 1), date(1888, 12, 31), "range"),
    ("1941/..", "period", date(1941, 1, 1), None, "range"),
    ("../1941", "period", None, date(1941, 12, 31), "range"),
])
def test_interval(value, kind, start, end, precision):
    assert temporal_interval(info(value, kind)) == (start, end, precision)


@pytest.mark.parametrize("value,kind", [
    (None, "unknown"), (None, "atemporal"), ("1900/1850", "period"), ("../..", "period"),
])
def test_no_interval(value, kind):
    assert temporal_interval(info(value, kind)) is None


def test_open_range_is_repaired_to_iso_form():
    t, anomalies = normalize_temporal(info("1941/", "period"))
    assert t.value == "1941/.." and anomalies == []


def test_kind_name_as_value_is_dropped_and_recorded():
    t, anomalies = normalize_temporal(info("unknown", "year"))
    assert t.value is None and anomalies


def test_unplaced_kinds_lose_their_value():
    t, anomalies = normalize_temporal(info("1900", "atemporal"))
    assert t.value is None and anomalies


@pytest.mark.parametrize("value,kind", [
    ("1833-02-30", "date"), ("1833-13", "date"), ("1900/1850", "period"), ("../..", "period"),
])
def test_a_well_formed_value_with_no_real_span_is_recorded(value, kind):
    _, anomalies = normalize_temporal(info(value, kind))
    assert anomalies == [f"value {value!r} does not denote a calendar interval"]


def test_a_range_of_centuries_is_a_valid_period():
    t, anomalies = normalize_temporal(info("XIX/XX", "period"))
    assert anomalies == []
    assert temporal_interval(t) == (date(1800, 1, 1), date(1999, 12, 31), "range")
