import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "plugins" / "jarvis_trading_intelligence.py"
SPEC = importlib.util.spec_from_file_location("jarvis_trading_intelligence", MODULE_PATH)
trading = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trading)


class TradingIntelligenceTests(unittest.TestCase):
    def test_plugin_contract(self):
        self.assertEqual(trading.PLUGIN["name"], "jarvis_trading_intelligence")
        self.assertTrue(callable(trading.run))
        self.assertIn("NEVER places live orders", trading.PLUGIN["description"])

    def test_bullish_engulfing(self):
        candles = [
            {"open": 10, "high": 10.5, "low": 8.5, "close": 9},
            {"open": 8.8, "high": 11, "low": 8.4, "close": 10.7},
        ]
        self.assertIn("bullish_engulfing", trading._patterns(candles))

    def test_inside_bar_and_false_breakout(self):
        candles = [
            {"open": 10, "high": 12, "low": 8, "close": 10},
            {"open": 10, "high": 11, "low": 9, "close": 10.2},
            {"open": 10.2, "high": 12.5, "low": 9.8, "close": 11.5},
        ]
        self.assertIn("bearish_inside_bar_false_breakout", trading._patterns(candles))

    def test_position_size_and_reward_risk(self):
        result = trading._risk(100, 95, 110, "long", 10000, 1, 1)
        self.assertEqual(result["risk_cash"], 100)
        self.assertEqual(result["position_units"], 20)
        self.assertEqual(result["risk_reward"], 2)

    def test_simulation_has_both_outcomes(self):
        result = trading._simulate({
            "entry": 100, "stop_loss": 95, "take_profit": 110,
            "side": "long", "account_balance": 10000,
            "risk_percent": 1, "point_value": 1,
        })
        self.assertEqual(result["outcomes"]["stop_loss_hit"]["gross_pnl"], -100)
        self.assertEqual(result["outcomes"]["take_profit_hit"]["gross_pnl"], 200)
        self.assertEqual(result["status"], "hypothetical_only")

    def test_invalid_side_rejected(self):
        with self.assertRaises(ValueError):
            trading._risk(100, 95, 110, "buy", 10000, 1, 1)

    def test_risk_above_cap_rejected(self):
        with self.assertRaises(ValueError):
            trading._risk(100, 95, 110, "long", 10000, 2.1, 1)

    def test_bad_ohlc_rejected(self):
        with self.assertRaises(ValueError):
            trading._candles([{"open": 10, "high": 9, "low": 8, "close": 10.5}])

    def test_plugin_handles_missing_data_without_crashing(self):
        result = trading.run({"action": "analyze"})
        self.assertIn("could not be completed", result)

    def test_unknown_action_is_safe(self):
        self.assertIn("Unsupported action", trading.run({"action": "execute_live"}))


if __import__("__main__").__name__ == "__main__":
    unittest.main()
