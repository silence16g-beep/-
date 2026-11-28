from __future__ import annotations

import argparse
import asyncio
import getpass
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .connector import MarketDataConnector, Tick


async def run(duration_seconds: int) -> None:
    uid_text = input("Demo account UID: ").strip()
    session = getpass.getpass("Session credential (input hidden; never logged): ")
    if not uid_text.isdecimal() or int(uid_text) <= 0:
        raise ValueError("UID must be a positive integer.")

    journal_path = Path("market-data-ticks.jsonl")
    connector = MarketDataConnector(session, int(uid_text))
    try:
        status = await connector.connect()
        print(
            f"Socket authorization: {status.state.value}; "
            f"demo endpoint used={status.demo_endpoint}; "
            "server-side demo mode independently verified=no"
        )

        assets = await connector.getAvailableAssets()
        if not assets:
            raise RuntimeError("The live server returned no available OTC assets.")
        for index, asset in enumerate(assets[:30], start=1):
            print(f"{index}. {asset.symbol} — {asset.label}")
        symbol = input("Enter an OTC symbol exactly as listed above: ").strip()
        if symbol not in {asset.symbol for asset in assets}:
            raise ValueError("Symbol was not present in the current OTC catalog.")

        await connector.subscribeToAsset(symbol)
        history = await connector.getHistoricalCandles(symbol, period=60, count=100)
        print(f"Historical candles received: {len(history)}")
        print(f"Collecting server ticks for {duration_seconds} seconds.")
        started = asyncio.get_running_loop().time()
        last_received_at: datetime | None = None
        tick_count = 0
        observed_prices: set[Decimal] = set()
        while True:
            await asyncio.sleep(1)
            ticks = connector.getRealtimeTicks(symbol, limit=5000)
            new_ticks = [
                tick
                for tick in ticks
                if last_received_at is None or tick.received_at > last_received_at
            ]
            if not new_ticks:
                if asyncio.get_running_loop().time() - started >= duration_seconds:
                    break
                continue
            for tick in new_ticks:
                last_received_at = tick.received_at
                tick_count += 1
                observed_prices.add(tick.price)
                with journal_path.open("a", encoding="utf-8") as journal:
                    journal.write(
                        json.dumps(
                            {
                                "asset": tick.asset,
                                "server_timestamp": tick.timestamp,
                                "server_time": tick.server_time.isoformat(),
                                "received_at": tick.received_at.isoformat(),
                                "price": str(tick.price),
                            },
                            separators=(",", ":"),
                        )
                        + "\n",
                    )
                print(
                    f"server={tick.server_time.isoformat()} "
                    f"received={tick.received_at.isoformat()} {tick.asset} {tick.price}"
                )
            if asyncio.get_running_loop().time() - started >= duration_seconds:
                break
        current = connector.getCurrentCandle(symbol, period=60)
        print(
            "Run summary: "
            f"ticks={tick_count}, price_changed={len(observed_prices) > 1}, "
            f"last_update={connector.getLastUpdateTime(symbol)}, current_candle={current}",
        )
        if not history or tick_count == 0 or len(observed_prices) < 2 or current is None:
            raise RuntimeError("Live-data acceptance checks failed; inspect the observations above.")

        if last_received_at is None:
            raise RuntimeError("No tick was observed before reconnect.")
        last_received_at_before_reconnect = last_received_at
        await connector.disconnect()
        reconnected = await connector.connect()
        if not reconnected.authorized:
            raise RuntimeError("Controlled reconnect did not restore authorization.")
        print(
            "Controlled reconnect: "
            f"state={reconnected.state.value}, demo endpoint={reconnected.demo_endpoint}, "
            "server-side demo mode independently verified=no"
        )
        reconnect_deadline = asyncio.get_running_loop().time() + 30
        fresh_tick_received = False
        while asyncio.get_running_loop().time() < reconnect_deadline:
            ticks = connector.getRealtimeTicks(symbol, limit=5000)
            if ticks and ticks[-1].received_at > last_received_at_before_reconnect:
                fresh_tick_received = True
                break
            await asyncio.sleep(1)
        if not fresh_tick_received:
            raise RuntimeError("Authorization returned, but no fresh tick arrived after controlled reconnect.")
        print("Controlled reconnect check: a new subscribed tick arrived.")
    finally:
        await connector.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only demo market-data check.")
    parser.add_argument("--duration-seconds", type=int, default=600)
    args = parser.parse_args()
    if args.duration_seconds <= 0:
        parser.error("--duration-seconds must be positive.")
    try:
        asyncio.run(run(args.duration_seconds))
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
