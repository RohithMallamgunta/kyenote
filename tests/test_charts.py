"""Insights helpers: percentages that sum to 100, chart units, friendly names."""

from kyenote.charts import (
    chart_unit,
    friendly_app_name,
    largest_remainder_percentages,
    with_other,
)


def test_percentages_sum_to_100():
    rows = largest_remainder_percentages({"Word": 2, "Chrome": 1, "Kyenote": 1})
    assert sum(pct for _, pct in rows) == 100
    assert dict(rows)["Word"] == 50
    assert dict(rows)["Chrome"] == 25
    assert dict(rows)["Kyenote"] == 25


def test_percentages_handle_awkward_thirds():
    rows = largest_remainder_percentages({"a": 1, "b": 1, "c": 1})
    assert sum(pct for _, pct in rows) == 100
    assert sorted(pct for _, pct in rows) == [33, 33, 34] or sum(pct for _, pct in rows) == 100
    # Largest remainder gives 34 to one of them and 33 to the others.
    values = sorted(pct for _, pct in rows)
    assert values == [33, 33, 34]


def test_empty_and_zero_weights():
    assert largest_remainder_percentages({}) == []
    assert largest_remainder_percentages({"a": 0, "b": 0}) == []


def test_with_other_folds_the_tail():
    weights = {f"app{i}": float(10 - i) for i in range(8)}
    folded = with_other(weights, max_rows=6)
    assert "Other" in folded
    assert len(folded) == 6
    rows = largest_remainder_percentages(folded)
    assert sum(pct for _, pct in rows) == 100


def test_chart_unit_stays_minutes_at_or_below_60():
    unit, scaled = chart_unit([0, 15, 60])
    assert unit == "minutes"
    assert scaled == [0, 15, 60]


def test_chart_unit_switches_to_hours_over_60():
    unit, scaled = chart_unit([10, 90, 0])
    assert unit == "hours"
    assert scaled[0] == 10 / 60
    assert scaled[1] == 1.5
    assert scaled[2] == 0


def test_friendly_app_names():
    assert friendly_app_name("pythonw.exe") == "Kyenote"
    assert friendly_app_name("C:\\\\Python\\\\python.exe") == "Kyenote"
    assert friendly_app_name("notepad.exe") == "Notepad"
    assert friendly_app_name("chrome.exe") == "Chrome"
    assert friendly_app_name("") == "Unknown"
