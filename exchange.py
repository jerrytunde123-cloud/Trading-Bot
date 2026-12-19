"""Bybit V5 linear-perpetual client + paper broker.

Only USDT-margined linear contracts. One-way position mode assumed.
All amounts are strings on the wire; helpers do the rounding.
"""
import hashlib
import hmac
import json
import math
import time
from decimal import Decimal, ROUND_DOWN
from urllib.parse import urlencode

import requests

MAIN = "https://api.bybit.com"
TEST = "https://api-testnet.bybit.com"
BINANCE_MAIN = "https://api.binance.com"


class BybitError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"Bybit {code}: {msg}")
        self.code = code
        self.msg = msg


def _dec(x):
    return Decimal(str(x))


def round_step(value, step, mode=ROUND_DOWN):
    if step <= 0:
        return float(value)
    d = _dec(value)
    s = _dec(step)
    return float((d / s).to_integral_value(rounding=mode) * s)


def fmt_num(x):
    s = format(_dec(x), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


class Bybit:
    def __init__(self, key="", secret="", testnet=True, recv_window=10000):
        self.key = key
        self.secret = secret
        self.base = TEST if testnet else MAIN
        self.recv = str(recv_window)
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Linux; Android) bybit-auto-bot",
            "Content-Type": "application/json",
        })

    # -------------------- low level --------------------
    def _sign(self, payload):
        return hmac.new(self.secret.encode(), payload.encode(),
                        hashlib.sha256).hexdigest()

    def _headers(self, ts, sign):
        return {
            "X-BAPI-API-KEY": self.key,
            "X-BAPI-TIMESTAMP": ts,
            "X-BAPI-RECV-WINDOW": self.recv,
            "X-BAPI-SIGN": sign,
            "X-BAPI-SIGN-TYPE": "2",
        }

    def get(self, path, params=None, auth=False, timeout=15):
        params = params or {}
        query = urlencode(params)
        url = self.base + path + (("?" + query) if query else "")
        headers = {}
        if auth:
            ts = str(int(time.time() * 1000))
            headers = self._headers(ts, self._sign(ts + self.key + self.recv + query))
        r = self.session.get(url, headers=headers, timeout=(5, 10))
        return self._handle(r)

    def post(self, path, payload, auth=True, timeout=15):
        body = json.dumps(payload, separators=(",", ":"))
        headers = {}
        if auth:
            ts = str(int(time.time() * 1000))
            headers = self._headers(ts, self._sign(ts + self.key + self.recv + body))
            headers["Content-Type"] = "application/json"
        r = self.session.post(self.base + path, data=body, headers=headers,
                              timeout=(5, 10))
        return self._handle(r)

    @staticmethod
    def _handle(r):
        try:
            j = r.json()
        except Exception:
            raise BybitError(r.status_code, r.text[:200])
        if j.get("retCode", 0) != 0:
            raise BybitError(j.get("retCode"), j.get("retMsg"))
        return j.get("result", {})

    # -------------------- account / market data --------------------
    def wallet_equity(self):
        res = self.get("/v5/account/wallet-balance",
                       {"accountType": "UNIFIED", "coin": "USDT"}, auth=True)
        rows = res.get("list", [])
        if not rows:
            return 0.0
        w = rows[0]
        eq = w.get("totalEquity")
        if eq in (None, ""):
            coins = w.get("coin", [])
            eq = coins[0].get("walletBalance", "0") if coins else "0"
        return float(eq)

    def instrument(self, symbol):
        res = self.get("/v5/market/instruments-info",
                       {"category": "linear", "symbol": symbol})
        rows = res.get("list", [])
        if not rows:
            raise BybitError(0, f"instrument {symbol} not found")
        it = rows[0]
        lot = it.get("lotSizeFilter", {})
        pf = it.get("priceFilter", {})
        qty_step = float(lot.get("qtyStep", "0.001"))
        tick = float(pf.get("tickSize", "0.01"))
        return {
            "qty_step": qty_step,
            "min_qty": float(lot.get("minOrderQty", qty_step)),
            "max_qty": float(lot.get("maxMktOrderQty", lot.get("maxOrderQty", "1e9"))),
            "min_notional": float(lot.get("minNotionalValue", "5")),
            "tick": tick,
            "qty_dec": max(0, -int(math.floor(math.log10(qty_step)))),
            "price_dec": max(0, -int(math.floor(math.log10(tick)))),
        }

    def set_leverage(self, symbol, leverage):
        try:
            return self.post("/v5/position/set-leverage", {
                "category": "linear", "symbol": symbol,
                "buyLeverage": fmt_num(leverage),
                "sellLeverage": fmt_num(leverage),
            })
        except BybitError as e:
            if e.code in (110043, 110044):
                return {"ok": True, "note": e.msg}
            raise

    def positions(self, symbol=None):
        p = {"category": "linear", "settleCoin": "USDT"}
        if symbol:
            p["symbol"] = symbol
        return self.get("/v5/position/list", p, auth=True).get("list", [])

    def open_positions(self):
        return [p for p in self.positions() if float(p.get("size", 0)) != 0]

    def ticker(self, symbol):
        res = self.get("/v5/market/tickers",
                       {"category": "linear", "symbol": symbol})
        rows = res.get("list", [])
        return float(rows[0]["lastPrice"]) if rows else 0.0

    # -------------------- orders --------------------
    def market_order(self, symbol, side, qty, sl=None, tp=None,
                     reduce_only=False, position_idx=0):
        payload = {
            "category": "linear", "symbol": symbol, "side": side,
            "orderType": "Market", "qty": fmt_num(qty),
            "timeInForce": "IOC", "positionIdx": position_idx,
            "reduceOnly": bool(reduce_only),
        }
        if sl or tp:
            payload.update({
                "tpslMode": "Full",
                "tpTriggerBy": "LastPrice",
                "slTriggerBy": "LastPrice",
            })
            if sl:
                payload["stopLoss"] = fmt_num(sl)
            if tp:
                payload["takeProfit"] = fmt_num(tp)
        return self.post("/v5/order/create", payload)

    def set_trading_stop(self, symbol, sl=None, tp=None, position_idx=0):
        payload = {
            "category": "linear", "symbol": symbol,
            "positionIdx": position_idx, "tpslMode": "Full",
            "tpTriggerBy": "LastPrice", "slTriggerBy": "LastPrice",
        }
        if sl:
            payload["stopLoss"] = fmt_num(sl)
        if tp:
            payload["takeProfit"] = fmt_num(tp)
        return self.post("/v5/position/trading-stop", payload)

    def close_position(self, symbol, side, qty, position_idx=0):
        exit_side = "Sell" if side == "Buy" else "Buy"
        return self.market_order(symbol, exit_side, qty, reduce_only=True,
                                 position_idx=position_idx)

    def closed_pnl(self, symbol, limit=20):
        return self.get("/v5/position/closed-pnl", {
            "category": "linear", "symbol": symbol, "limit": limit,
        }, auth=True).get("list", [])


# -------------------- Binance fallback klines --------------------
_BIN_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]
_BIN_INTERVAL = {"1": "1m", "3": "3m", "5": "5m", "15": "15m", "30": "30m",
                 "60": "1h", "120": "2h", "240": "4h", "D": "1d"}


def binance_klines(symbol, interval, limit=400, timeout=(4, 8), end_time=None):
    iv = _BIN_INTERVAL.get(interval, interval)
    last = None
    for host in _BIN_HOSTS:
        try:
            params = {"symbol": symbol, "interval": iv,
                      "limit": min(int(limit), 1000)}
            if end_time is not None:
                params["endTime"] = int(end_time)
            r = requests.get(host + "/api/v3/klines", params=params,
                             timeout=timeout)
            if r.status_code != 200:
                last = f"HTTP {r.status_code}"
                continue
            rows = r.json()
            bars = []
            for k in rows:
                bars.append({"ts": int(k[0]), "o": float(k[1]), "h": float(k[2]),
                             "l": float(k[3]), "c": float(k[4]), "v": float(k[5])})
            if bars:
                return bars
            last = "empty response"
        except Exception as e:
            last = str(e)
    raise RuntimeError(f"binance fallback failed: {last}")
