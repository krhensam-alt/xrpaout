import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("MOCK_MODE", "True")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import config
import ai_engine
import scheduler
import pandas as pd


def ind(**kw):
    base = {"close": 110.0, "ema_trend": 100.0, "breakout_high": 105.0,
            "btc_close": 200.0, "btc_ema": 150.0}
    base.update(kw)
    return base


class BtcTrendFilterTest(unittest.TestCase):
    def setUp(self):
        self._orig = config.BTC_TREND_EMA_PERIOD
        config.BTC_TREND_EMA_PERIOD = 200

    def tearDown(self):
        config.BTC_TREND_EMA_PERIOD = self._orig

    def test_a_buy_when_btc_above_ema(self):
        self.assertEqual(ai_engine.rule_engine_decision(ind())["decision"], "BUY")

    def test_b_hold_when_btc_at_or_below_ema(self):
        for btc_close in (150.0, 120.0):
            r = ai_engine.rule_engine_decision(ind(btc_close=btc_close))
            self.assertEqual(r["decision"], "HOLD")
            self.assertIn("BTC 추세 필터", r["reason"])

    def test_c_hold_when_btc_data_missing(self):
        r = ai_engine.rule_engine_decision(ind(btc_close=None, btc_ema=None))
        self.assertEqual(r["decision"], "HOLD")
        self.assertIn("BTC 추세 필터", r["reason"])
        d = dict(ind()); d.pop("btc_close"); d.pop("btc_ema")
        self.assertEqual(ai_engine.rule_engine_decision(d)["decision"], "HOLD")

    def test_c2_fetch_failure_returns_empty(self):
        with mock.patch("pyupbit.get_ohlcv", side_effect=RuntimeError("x")):
            self.assertEqual(scheduler.fetch_btc_trend(), {})
        with mock.patch("pyupbit.get_ohlcv", return_value=None):
            self.assertEqual(scheduler.fetch_btc_trend(), {})

    def test_d_period_zero_disables_filter(self):
        config.BTC_TREND_EMA_PERIOD = 0
        self.assertEqual(ai_engine.rule_engine_decision(ind(btc_close=1.0))["decision"], "BUY")
        d = dict(ind()); d.pop("btc_close"); d.pop("btc_ema")
        self.assertEqual(ai_engine.rule_engine_decision(d)["decision"], "BUY")
        self.assertEqual(scheduler.fetch_btc_trend(), {})

    def test_e_holding_unaffected(self):
        for btc_close in (200.0, 1.0, None):
            r = ai_engine.rule_engine_decision(ind(btc_close=btc_close), is_holding=True)
            self.assertEqual(r["decision"], "HOLD")
            self.assertNotIn("BTC 추세 필터", r["reason"])
        r = ai_engine.rule_engine_decision(ind(close=90.0, btc_close=1.0), is_holding=True)
        self.assertEqual(r["decision"], "SELL")

    def test_ema_matches_backtest_and_drops_open_candle(self):
        idx = pd.date_range("2020-01-01", periods=300, freq="h")
        df = pd.DataFrame({"close": [float(i) for i in range(300)]}, index=idx)
        with mock.patch("pyupbit.get_ohlcv", return_value=df), \
             mock.patch.object(scheduler, "drop_unclosed_candle", side_effect=lambda d: d.iloc[:-1]):
            r = scheduler.fetch_btc_trend()
        exp = df["close"].iloc[:-1].ewm(span=200, adjust=False).mean().iloc[-1]
        self.assertAlmostEqual(r["btc_ema"], exp)
        self.assertEqual(r["btc_close"], 298.0)


if __name__ == "__main__":
    unittest.main()
