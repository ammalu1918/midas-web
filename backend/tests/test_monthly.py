"""The monthly outlook: ranges, base rates, calibration and its wording. No network."""

import math
import random
from datetime import date, timedelta
from pathlib import Path

from midas_web.reporting import monthly
from midas_web.reporting.monthly import calibration, outlook, scored
from test_track_record import App

START = date(2022, 1, 3)


def walk(n: int, seed: int = 1, drift: float = 0.0004, vol: float = 0.015) -> dict[date, float]:
    rng = random.Random(seed)
    price, out = 100.0, {}
    for i in range(n):
        price *= math.exp(drift + rng.gauss(0, vol))
        out[START + timedelta(days=i)] = price
    return out


def test_a_bar_after_as_of_has_no_effect_on_the_range() -> None:
    closes = walk(700)
    as_of = START + timedelta(days=599)
    plain = outlook({d: c for d, c in closes.items() if d <= as_of}, as_of)
    with_later = outlook(closes, as_of)
    assert plain is not None and plain == with_later


def test_long_history_gives_empirical_bands_in_order() -> None:
    found = outlook(walk(800), START + timedelta(days=799))
    assert found is not None and found["method"] == "empirical"
    b = found["band"]
    assert b["p5"] < b["p16"] < 0.5 and b["p16"] < b["p84"] < b["p95"]
    assert "low evidence" not in found["flags"]
    assert found["base"]["months"] >= 30 and found["base"]["worst_month"] <= found["base"]["median"]
    assert found["label"] == "Outlook, not a forecast."


def test_short_history_is_scaled_and_flagged_and_too_short_gives_nothing() -> None:
    found = outlook(walk(200), START + timedelta(days=199))
    assert found is not None and found["method"] == "scaled volatility"
    assert "low evidence" in found["flags"]
    assert found["band"]["p95"] > found["band"]["p84"] > 0 > found["band"]["p16"]
    assert outlook(walk(40), START + timedelta(days=39)) is None


def test_a_fat_tailed_name_is_flagged() -> None:
    closes = walk(800, vol=0.005)
    days = sorted(closes)
    # One crash of 40% in a day, held.
    for d in days[600:]:
        closes[d] *= 0.6
    found = outlook(closes, days[-1])
    assert found is not None and "fat tails" in found["flags"]


def record(as_of: date, p16: float = -0.05, p84: float = 0.05) -> dict:
    return {"symbol": "AAA", "as_of": as_of.isoformat(),
            "band": {"p5": p16 * 2, "p16": p16, "p84": p84, "p95": p84 * 2}}


def test_scoring_waits_for_the_month_and_checks_the_bands() -> None:
    closes = {START + timedelta(days=i): 100.0 + (min(i, 21)) for i in range(30)}
    rec = record(START)
    assert scored(rec, {d: c for d, c in closes.items() if d <= START + timedelta(days=15)}) is None
    got = scored(rec, closes)
    assert got is not None and got["end"] == (START + timedelta(days=21)).isoformat()
    assert math.isclose(got["realized"], 0.21) and not got["in68"] and not got["in90"]


def test_probabilities_stay_off_until_the_ranges_have_held_up() -> None:
    few = calibration([{"symbol": "A", "in68": True, "in90": True}] * 5)
    assert few["probabilities"] is False and few["months"] == 5
    good = [{"symbol": "A", "in68": i % 100 < 68, "in90": i % 100 < 90} for i in range(100)]
    assert calibration(good)["probabilities"] is True
    poor = [{"symbol": "A", "in68": i % 2 == 0, "in90": i % 2 == 0} for i in range(100)]
    shown = calibration(poor)
    assert shown["probabilities"] is False and shown["share68"] == 0.5
    assert calibration([])["share68"] is None


def test_records_are_stored_once_and_never_changed(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    store = app.store
    found = outlook(walk(800), START + timedelta(days=799))
    assert found is not None
    row = {"symbol": "ZZTEST", "version": 99, **found}
    before = len([r for r in store.outlook_records() if r["symbol"] == "ZZTEST"])
    store.add_outlooks([row])
    store.add_outlooks([{**row, "band": {**row["band"], "p5": 9.0}}])  # a later run changes nothing
    mine = [r for r in store.outlook_records() if r["symbol"] == "ZZTEST"]
    assert len(mine) == before + 1 and mine[-1]["band"]["p5"] != 9.0


def test_the_module_never_says_predicted_price_or_target() -> None:
    text = Path(monthly.__file__).read_text().lower()
    for phrase in ("predicted price", "price target", "will rise", "guaranteed"):
        assert phrase not in text.replace('"predicted price", "price target"', "")


def test_the_page_reads_with_no_reports(tmp_path: Path) -> None:
    body = App(tmp_path, key=False).client.get("/api/monthly-outlook").json()
    assert body["outlooks"] == {} and body["label"] == "Outlook, not a forecast."
