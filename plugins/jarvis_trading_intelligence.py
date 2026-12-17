"""Jarvis Trading Intelligence — deterministic, broker-neutral analysis tools.

This first release is intentionally analysis/simulation only. It does not connect
to brokers, place orders, or claim predictive certainty. Broker execution must be
implemented separately behind explicit, tested risk controls.
"""
from __future__ import annotations

import math
from typing import Any

PLUGIN = {
    "name": "jarvis_trading_intelligence",
    "description": (
        "Analyze OHLC candlestick data, identify pin bars, bullish/bearish engulfing "
        "patterns, inside bars and false breakouts; assess trend/market context; "
        "calculate risk and position size; simulate trade outcomes; and backtest "
        "simple candle-pattern signals. Use for trading education and analysis. "
        "This version is analysis-only and NEVER places live orders."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "analyze, simulate, or backtest"},
            "symbol": {"type": "STRING", "description": "Instrument symbol, e.g. EURUSD or BTCUSDT"},
            "timeframe": {"type": "STRING", "description": "Candle timeframe, e.g. 1h or 1d"},
            "candles": {"type": "ARRAY", "description": "Chronological OHLC candles: [{open,high,low,close}, ...]"},
            "account_balance": {"type": "NUMBER", "description": "Account equity in account currency"},
            "risk_percent": {"type": "NUMBER", "description": "Risk percentage per hypothetical trade (0.1 to 2)"},
            "entry": {"type": "NUMBER", "description": "Hypothetical entry price"},
            "stop_loss": {"type": "NUMBER", "description": "Hypothetical stop price"},
            "take_profit": {"type": "NUMBER", "description": "Hypothetical target price"},
            "side": {"type": "STRING", "description": "long or short"},
            "point_value": {"type": "NUMBER", "description": "Account-currency value per one price unit per unit traded"},
        },
        "required": ["action"],
    },
}

MAX_CANDLES = 5000
MAX_RISK_PERCENT = 2.0


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric.")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")
    return value


def _candles(raw: Any) -> list[dict[str, float]]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("Provide a non-empty candles array.")
    if len(raw) > MAX_CANDLES:
        raise ValueError(f"At most {MAX_CANDLES} candles are accepted per request.")
    result = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"Candle {index} must be an object.")
        candle = {k: _number(item.get(k), f"candle[{index}].{k}")
                  for k in ("open", "high", "low", "close")}
        if candle["high"] < max(candle["open"], candle["close"], candle["low"]):
            raise ValueError(f"Candle {index} has an invalid high.")
        if candle["low"] > min(candle["open"], candle["close"], candle["high"]):
            raise ValueError(f"Candle {index} has an invalid low.")
        result.append(candle)
    return result


def _body(c: dict) -> float:
    return abs(c["close"] - c["open"])


def _range(c: dict) -> float:
    return c["high"] - c["low"]


def _patterns(cs: list[dict]) -> list[str]:
    if not cs:
        return []
    c = cs[-1]
    span = _range(c)
    if span <= 0:
        return []
    body = _body(c)
    upper = c["high"] - max(c["open"], c["close"])
    lower = min(c["open"], c["close"]) - c["low"]
    found = []
    if body / span <= 0.35 and lower >= body * 2 and upper <= max(body, span * 0.12):
        found.append("bullish_pin_bar")
    if body / span <= 0.35 and upper >= body * 2 and lower <= max(body, span * 0.12):
        found.append("bearish_pin_bar")
    if len(cs) >= 2:
        p = cs[-2]
        if p["close"] < p["open"] and c["close"] > c["open"] and c["open"] <= p["close"] and c["close"] >= p["open"]:
            found.append("bullish_engulfing")
        if p["close"] > p["open"] and c["close"] < c["open"] and c["open"] >= p["close"] and c["close"] <= p["open"]:
            found.append("bearish_engulfing")
        if c["high"] < p["high"] and c["low"] > p["low"]:
            found.append("inside_bar")
        # The prior candle must be an inside bar; the current candle then
        # sweeps the mother-bar boundary and closes back inside.
        if len(cs) >= 3:
            mother, inside = cs[-3], cs[-2]
            if inside["high"] < mother["high"] and inside["low"] > mother["low"]:
                if c["high"] > mother["high"] and c["close"] < mother["high"]:
                    found.append("bearish_inside_bar_false_breakout")
                if c["low"] < mother["low"] and c["close"] > mother["low"]:
                    found.append("bullish_inside_bar_false_breakout")
    return found


def _trend(cs: list[dict]) -> str:
    if len(cs) < 6:
        return "insufficient_data"
    closes = [x["close"] for x in cs[-6:]]
    if all(a < b for a, b in zip(closes, closes[1:])):
        return "short_term_uptrend"
    if all(a > b for a, b in zip(closes, closes[1:])):
        return "short_term_downtrend"
    if max(closes) - min(closes) <= max(abs(closes[-1]) * 0.005, 1e-12):
        return "possible_range"
    return "mixed_or_choppy"


def _risk(entry: float, stop: float, target: float, side: str,
          balance: float, risk_pct: float, point_value: float) -> dict:
    if side not in ("long", "short"):
        raise ValueError("side must be 'long' or 'short'.")
    if balance <= 0 or point_value <= 0:
        raise ValueError("account_balance and point_value must be positive.")
    if not 0 < risk_pct <= MAX_RISK_PERCENT:
        raise ValueError(f"risk_percent must be greater than 0 and no more than {MAX_RISK_PERCENT}.")
    stop_distance = entry - stop if side == "long" else stop - entry
    reward_distance = target - entry if side == "long" else entry - target
    if stop_distance <= 0 or reward_distance <= 0:
        raise ValueError("Prices are invalid for the selected side: stop and target must be on the correct sides of entry.")
    risk_cash = balance * risk_pct / 100.0
    units = risk_cash / (stop_distance * point_value)
    return {
        "risk_cash": round(risk_cash, 2),
        "stop_distance": round(stop_distance, 8),
        "reward_distance": round(reward_distance, 8),
        "risk_reward": round(reward_distance / stop_distance, 3),
        "position_units": round(units, 8),
        "planned_reward_cash": round(units * reward_distance * point_value, 2),
        "warning": "Position size is an estimate. Contract size, lot rules, leverage, currency conversion, fees, spread and slippage must be verified with the broker.",
    }


def _simulate(p: dict) -> dict:
    entry = _number(p.get("entry"), "entry")
    stop = _number(p.get("stop_loss"), "stop_loss")
    target = _number(p.get("take_profit"), "take_profit")
    side = str(p.get("side", "")).lower()
    balance = _number(p.get("account_balance"), "account_balance")
    risk_pct = _number(p.get("risk_percent", 1), "risk_percent")
    point_value = _number(p.get("point_value", 1), "point_value")
    plan = _risk(entry, stop, target, side, balance, risk_pct, point_value)
    return {"status": "hypothetical_only", "side": side, **plan,
            "outcomes": {
                "stop_loss_hit": {"gross_pnl": -plan["risk_cash"], "equity_after": round(balance - plan["risk_cash"], 2)},
                "take_profit_hit": {"gross_pnl": plan["planned_reward_cash"], "equity_after": round(balance + plan["planned_reward_cash"], 2)},
                "neither_hit": {"gross_pnl": 0.0, "equity_after": round(balance, 2)},
            },
            "assumptions": "No gap risk, fees, spread, funding, swap, partial fills or slippage included."}


def _analyze(cs: list[dict], p: dict) -> dict:
    patterns = _patterns(cs)
    trend = _trend(cs)
    bullish = any(x.startswith("bullish") for x in patterns)
    bearish = any(x.startswith("bearish") for x in patterns)
    if bullish and not bearish:
        bias = "bullish_pattern"
    elif bearish and not bullish:
        bias = "bearish_pattern"
    elif bullish and bearish:
        bias = "conflicting_patterns"
    else:
        bias = "no_qualifying_pattern"
    aligned = ((bias == "bullish_pattern" and trend == "short_term_uptrend") or
               (bias == "bearish_pattern" and trend == "short_term_downtrend"))
    # This is a transparent rule count, not a probability or win-rate forecast.
    score = min(100, 25 * bool(patterns) + 25 * aligned + 25 * (trend not in ("mixed_or_choppy", "insufficient_data")) + 25 * (len(cs) >= 20))
    return {
        "symbol": str(p.get("symbol", "unspecified")),
        "timeframe": str(p.get("timeframe", "unspecified")),
        "candles_analyzed": len(cs),
        "latest_close": cs[-1]["close"],
        "patterns": patterns,
        "trend_context": trend,
        "technical_bias": bias,
        "confluence_score": int(score),
        "score_explanation": "Rule-based confluence checklist only; not a probability of success, prediction, or guaranteed edge.",
        "decision": "watchlist_candidate_only" if score >= 50 and bias in ("bullish_pattern", "bearish_pattern") else "no_trade_signal",
        "limitations": ["Single timeframe only; no verified support/resistance or volume feed supplied.",
                        "Candlestick patterns require context and confirmation; no order is placed.",
                        "No indicator or score guarantees a profitable outcome."],
    }


def _backtest(cs: list[dict]) -> dict:
    # Educational one-bar-next-close toy test. Signals enter at next candle open,
    # exit at its close. This deliberately avoids pretending to model stops/targets.
    wins = losses = flats = 0
    returns = []
    for i in range(2, len(cs) - 1):
        signal = _patterns(cs[:i + 1])
        last = cs[i]
        direction = 1 if any(x.startswith("bullish") for x in signal) else -1 if any(x.startswith("bearish") for x in signal) else 0
        if not direction:
            continue
        nxt = cs[i + 1]
        pnl = direction * (nxt["close"] - nxt["open"])
        returns.append(pnl)
        if pnl > 0: wins += 1
        elif pnl < 0: losses += 1
        else: flats += 1
    total = len(returns)
    return {
        "status": "educational_backtest",
        "trades": total, "wins": wins, "losses": losses, "flat": flats,
        "win_rate_percent": round(wins / total * 100, 2) if total else None,
        "gross_price_units": round(sum(returns), 8),
        "warning": "Toy next-bar open-to-close test only. No spread, fees, slippage, gaps, sizing, stop-loss, take-profit, survivorship or out-of-sample controls. Not evidence of future performance.",
    }


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "analyze")).strip().lower()
        if action == "simulate":
            result = _simulate(parameters)
        elif action in ("analyze", "backtest"):
            cs = _candles(parameters.get("candles"))
            result = _analyze(cs, parameters) if action == "analyze" else _backtest(cs)
            if action == "backtest":
                result["symbol"] = str(parameters.get("symbol", "unspecified"))
                result["timeframe"] = str(parameters.get("timeframe", "unspecified"))
        else:
            return "Unsupported action. Choose analyze, simulate, or backtest."
        import json
        message = "Trading analysis (not financial advice; no live orders): " + json.dumps(result, separators=(",", ":"))
        if player and hasattr(player, "write_log"):
            try:
                player.write_log("JARVIS: Trading Intelligence completed an analysis-only request.")
            except Exception:
                pass
        return message
    except (TypeError, ValueError, OverflowError) as exc:
        return f"Trading analysis could not be completed: {exc}"
    except Exception as exc:
        return f"Trading analysis failed safely: {type(exc).__name__}: {exc}"
