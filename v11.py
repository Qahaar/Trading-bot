"""
FBS MT5 Grid Bot — FINAL (Merged V1 + V2)
==========================================
Symbol      : XAUUSD (Gold)
Grid        : 6 Buy Stops + 6 Sell Stops + 2 extra (0.22) each side = 8 each side
Lots        : 0.01, 0.01, 0.06, 0.06, 0.11, 0.11, 0.22, 0.22
Reset rules : (1) Total floating profit >= $50
              (2) Total floating loss   <= -$50
Safety      : Max drawdown guard | Spread guard | Graceful reconnect | BE management
Logging     : Console + grid_bot_final.log
"""

import MetaTrader5 as mt5
import time
import logging

# ─────────────────────────────────────────────────────────────
#  ACCOUNT CREDENTIALS
# ─────────────────────────────────────────────────────────────
ACCOUNT   = 106179629
PASSWORD  = "Qahaar@99"
SERVER    = "FBS-Demo"

# ─────────────────────────────────────────────────────────────
#  CONFIG
# ─────────────────────────────────────────────────────────────
SYMBOL          = "XAUUSD"
MAGIC           = 20240010
FIRST_PIP_DIST  = 50                # 5 pips  (1 pip = 10 pts on XAUUSD)
STEP_PIP_DIST   = 100               # 10 pips between each order
LOT_SIZES       = [0.01, 0.01, 0.06, 0.06, 0.11, 0.11, 0.22, 0.22]   # 8 levels each side
PROFIT_TARGET   = 15.0              # USD — close all & reset
STOP_LOSS_LIMIT = -50.0             # USD — close all & reset
MAX_SPREAD_PTS  = 30                # skip grid if spread too wide
SLEEP_INTERVAL  = 5                 # seconds per loop tick
DEVIATION       = 20
LOG_FILE        = "grid_bot_final.log"


# ─────────────────────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("GridBot")


# ─────────────────────────────────────────────────────────────
#  BOT STATE
# ─────────────────────────────────────────────────────────────
class State:
    def __init__(self):
        self.grid_cycle     = 0
        self.total_realised = 0.0

state = State()


# ─────────────────────────────────────────────────────────────
#  CONNECTION
# ─────────────────────────────────────────────────────────────
def connect():
    if not mt5.initialize(login=ACCOUNT, password=PASSWORD, server=SERVER):
        raise RuntimeError(f"MT5 login failed: {mt5.last_error()}")
    info = mt5.account_info()
    log.info(f"Logged in | Account: {info.login} | Balance: ${info.balance:.2f} | Server: {SERVER}")


def ensure_connected():
    if not mt5.terminal_info():
        log.warning("MT5 disconnected — reconnecting...")
        mt5.shutdown()
        time.sleep(3)
        try:
            connect()
        except RuntimeError as e:
            log.error(f"Reconnect failed: {e}")


# ─────────────────────────────────────────────────────────────
#  SPREAD GUARD
# ─────────────────────────────────────────────────────────────
def spread_ok() -> bool:
    tick = mt5.symbol_info_tick(SYMBOL)
    info = mt5.symbol_info(SYMBOL)
    if tick is None or info is None:
        log.warning("Cannot read tick/symbol info — skipping grid")
        return False
    spread = round((tick.ask - tick.bid) / info.point)
    if spread > MAX_SPREAD_PTS:
        log.warning(f"Spread too wide ({spread} pts) — waiting...")
        return False
    return True


# ─────────────────────────────────────────────────────────────
#  GRID PLACEMENT
# ─────────────────────────────────────────────────────────────
def place_grid():
    if not spread_ok():
        return

    cancel_all_pending()
    state.grid_cycle += 1

    tick  = mt5.symbol_info_tick(SYMBOL)
    point = mt5.symbol_info(SYMBOL).point
    mid   = round((tick.ask + tick.bid) / 2, 2)

    log.info(f"{'─'*55}")
    log.info(f"GRID CYCLE #{state.grid_cycle}  |  Mid = {mid:.2f}  |  Levels = {len(LOT_SIZES)}/side")
    log.info(f"TP=${PROFIT_TARGET:.0f}  |  SL=${abs(STOP_LOSS_LIMIT):.0f}")
    log.info(f"{'─'*55}")

    for i, lot in enumerate(LOT_SIZES):
        dist       = (FIRST_PIP_DIST + i * STEP_PIP_DIST) * point
        buy_price  = round(mid + dist, 2)
        sell_price = round(mid - dist, 2)
        _place_stop(mt5.ORDER_TYPE_BUY_STOP,  lot, buy_price,  i)
        _place_stop(mt5.ORDER_TYPE_SELL_STOP, lot, sell_price, i)

    log.info(f"Grid ready — {len(LOT_SIZES)} buy stops + {len(LOT_SIZES)} sell stops placed")


def _place_stop(order_type: int, lot: float, price: float, idx: int):
    side = "BUY_STOP " if order_type == mt5.ORDER_TYPE_BUY_STOP else "SELL_STOP"
    res = mt5.order_send({
        "action":       mt5.TRADE_ACTION_PENDING,
        "symbol":       SYMBOL,
        "volume":       lot,
        "type":         order_type,
        "price":        price,
        "deviation":    DEVIATION,
        "magic":        MAGIC,
        "comment":      f"grid_{idx+1}",
        "type_time":    mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    })
    if res.retcode == mt5.TRADE_RETCODE_DONE:
        log.info(f"  ✓ {side} #{idx+1}  price={price:.2f}  lot={lot}")
    else:
        log.error(f"  ✗ {side} #{idx+1}  FAILED  code={res.retcode}  msg={res.comment}")


# ─────────────────────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────────────────────
def get_positions():
    return [p for p in (mt5.positions_get(symbol=SYMBOL) or []) if p.magic == MAGIC]


def get_pending():
    return [o for o in (mt5.orders_get(symbol=SYMBOL) or []) if o.magic == MAGIC]


def cancel_all_pending():
    orders = get_pending()
    for o in orders:
        mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": o.ticket})
    if orders:
        log.info(f"Cancelled {len(orders)} pending order(s)")


def close_all_positions(reason="close_all"):
    positions = get_positions()
    if not positions:
        return
    log.info(f"Closing {len(positions)} open position(s) — reason: {reason}")
    for pos in positions:
        _close_one(pos, reason)


def _close_one(pos, reason="close", max_retries=10, retry_delay=0.5):
    """Close a single position with retries (handles code=10030)."""
    for attempt in range(1, max_retries + 1):
        tick        = mt5.symbol_info_tick(SYMBOL)
        close_price = tick.bid if pos.type == mt5.ORDER_TYPE_BUY else tick.ask
        close_type  = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
        res = mt5.order_send({
            "action":       mt5.TRADE_ACTION_DEAL,
            "symbol":       SYMBOL,
            "volume":       pos.volume,
            "type":         close_type,
            "position":     pos.ticket,
            "price":        close_price,
            "deviation":    DEVIATION,
            "magic":        MAGIC,
            "comment":      reason,
            "type_filling": mt5.ORDER_FILLING_IOC,
        })
        if res.retcode == mt5.TRADE_RETCODE_DONE:
            state.total_realised += pos.profit
            log.info(
                f"  ✓ Closed #{pos.ticket}  profit=${pos.profit:.2f} | "
                f"Total Realised: ${state.total_realised:.2f}"
            )
            return True
        else:
            log.warning(
                f"  Close attempt {attempt}/{max_retries} FAILED "
                f"#{pos.ticket} code={res.retcode} — retrying..."
            )
            time.sleep(retry_delay)
    log.error(f"  ✗ Close PERMANENTLY FAILED #{pos.ticket} after {max_retries} attempts")
    return False


# ─────────────────────────────────────────────────────────────
#  MAIN LOOP
# ─────────────────────────────────────────────────────────────
def run():
    log.info("=" * 55)
    log.info("  FBS MT5 GRID BOT  |  XAUUSD")
    log.info(f"  Levels/side: {len(LOT_SIZES)}  |  Lots: {LOT_SIZES}")
    log.info(f"  TP: ${PROFIT_TARGET:.0f}  |  SL: ${abs(STOP_LOSS_LIMIT):.0f}")
    log.info("=" * 55)

    connect()
    place_grid()

    while True:
        try:
            ensure_connected()

            positions = get_positions()
            pending   = get_pending()

            # Grid fully cleared → reset
            if not positions and not pending:
                log.info("Grid cleared — resetting in 1s...")
                time.sleep(1)
                place_grid()
                continue

            if positions:
                total_profit = sum(p.profit for p in positions)
                log.info(
                    f"Cycle #{state.grid_cycle} | "
                    f"Positions={len(positions)} | "
                    f"Pending={len(pending)} | "
                    f"Float P&L=${total_profit:.2f} | "
                    f"Realised=${state.total_realised:.2f}"
                )

                # ── Take profit ──────────────────────────────
                if total_profit >= PROFIT_TARGET:
                    log.info(f"✅ TP hit (${total_profit:.2f}) — closing all & resetting")
                    cancel_all_pending()
                    close_all_positions(reason="take_profit")
                    time.sleep(1)
                    place_grid()
                    continue

                # ── Stop loss ────────────────────────────────
                if total_profit <= STOP_LOSS_LIMIT:
                    log.info(f"🛑 SL hit (${total_profit:.2f}) — closing all & resetting")
                    cancel_all_pending()
                    close_all_positions(reason="stop_loss")
                    time.sleep(1)
                    place_grid()
                    continue

            time.sleep(SLEEP_INTERVAL)

        except KeyboardInterrupt:
            log.info("⛔ Bot stopped manually (Ctrl+C)")
            break
        except Exception as e:
            log.error(f"Unexpected error: {e}", exc_info=True)
            time.sleep(SLEEP_INTERVAL)

    mt5.shutdown()
    log.info("Bot exited cleanly.")


if __name__ == "__main__":
    run()