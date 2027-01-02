from datetime import date, timedelta

from mvs_index.db.timeseries_models import TsMetric, TsSource
from mvs_index.timeseries import aggregates as agg

DAY = date(2026, 12, 20)


def days(n, value=10.0):
    return {DAY - timedelta(i): value for i in range(n)}


def test_windows_by_kind_and_gaps():
    assert agg.window_result("flow", days(26), DAY, 28).value == 260
    assert agg.window_result("flow", days(25), DAY, 28) is None
    assert agg.window_result("flow", days(6), DAY, 7) is None
    assert agg.window_result("gauge", days(2, 4), DAY, 7).value == 4
    points = {DAY: 5.0, DAY - timedelta(1): 3.0}
    assert agg.window_result("rank", points, DAY, 7).value == 3
    assert agg.window_result("average", points, DAY, 7).value == 5


def test_counter_shift_and_anomalies():
    shifted = agg.window_result("counter", {DAY - timedelta(1): 15, DAY - timedelta(8): 10}, DAY, 7)
    assert (shifted.value, shifted.actual_days, shifted.flags) == (5, 7, 0)
    assert agg.window_result("counter", {DAY: 15, DAY - timedelta(10): 10}, DAY, 7) is None
    down = agg.window_result("counter", {DAY: 5, DAY - timedelta(7): 10}, DAY, 7)
    jump = agg.window_result("counter", {DAY: 5, DAY - timedelta(7): 0}, DAY, 7)
    assert (down.flags, jump.flags) == (agg.NEGATIVE, agg.FROM_ZERO)
    scores = agg.compare("counter", {"a": shifted, "b": down, "c": jump})
    assert scores == {"a": (1.0, 0.5), "b": (None, None), "c": (None, None)}


def test_percentiles_share_ties():
    assert agg.percentiles({"a": 1, "b": 2, "c": 2, "d": 9, "e": 10})["b"] == 0.375


def test_regional_uses_common_franchises_and_equal_weights():
    def lang(scale, n=20):
        return {f"Q{i}": agg.Result(scale * (i + 1), 1.0, 28) for i in range(n)}

    by_geo = {"lang:de": lang(100), "lang:it": lang(1000, 21), "lang:pl": lang(100)}
    out = agg.regional(by_geo, agg.EUROPE, 28)
    assert len(out["lang:it"]) == 20
    assert abs(out[agg.REGION_GEO]["Q0"][1] - 1 / 210) < 1e-9
    by_geo["lang:pl"]["Q0"] = agg.Result(29, 1.0, 28)
    assert agg.regional(by_geo, agg.EUROPE, 28) == {}


def test_metric_terms_only_narrow():
    source = TsSource(public_access="aggregate", allow_derived=True)
    assert agg.access(source, TsMetric(public_access="full")) == ("aggregate", True)
    assert agg.access(source, TsMetric(public_access="none")) == ("none", False)
