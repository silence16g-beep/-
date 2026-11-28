from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

from market_data_connector import ConnectionState, MarketDataConnector


class FakeEmit:
    def __init__(self) -> None:
        self.auth_payload = None
        self.auth_count = 0
        self.subscribed = []
        self.unsubscribed = []
        self.history_request = None

    async def auth(self, payload) -> None:
        self.auth_payload = payload
        self.auth_count += 1

    async def subscribe_to_asset(self, asset) -> None:
        self.subscribed.append(asset.value)

    async def change_asset(self, request) -> None:
        self.subscribed.append((request.asset.value, request.period))

    async def unsubscribe_from_asset(self, asset) -> None:
        self.unsubscribed.append(asset.value)

    async def unsubscribe_for_market_sentiment(self, asset) -> None:
        self.unsubscribed.append(asset.value)

    async def load_history_period(self, request) -> None:
        self.history_request = request


class FakeHandlers:
    def __init__(self) -> None:
        self.callbacks = {}

    def __getattr__(self, event: str):
        def register(callback) -> None:
            self.callbacks[event] = callback

        return register


class FakeClient:
    def __init__(self) -> None:
        self.on = FakeHandlers()
        self.emit = FakeEmit()
        self.authorized_event = asyncio.Event()
        self.connected_url = None
        self.disconnected = False

    async def connect(self, url) -> None:
        self.connected_url = url
        await self.on.callbacks["connect"]()
        self.authorized_event.set()
        await self.on.callbacks["success_auth"](None)

    async def disconnect(self) -> None:
        self.disconnected = True


def asset(symbol: str, *, otc: bool = True, active: bool = True):
    return SimpleNamespace(
        asset=SimpleNamespace(value=symbol),
        label=symbol,
        is_otc=otc,
        active=active,
        id=1,
    )


@pytest.mark.asyncio
async def test_connector_only_exposes_read_only_operations() -> None:
    connector = MarketDataConnector("local-test-secret", 123, client=FakeClient())
    public = {name for name in dir(connector) if not name.startswith("_")}
    assert {
        "connect",
        "disconnect",
        "connectionStatus",
        "getAvailableAssets",
        "subscribeToAsset",
        "unsubscribeFromAsset",
        "getRealtimeTicks",
        "getHistoricalCandles",
        "getLatestPrice",
        "getLastUpdateTime",
    } <= public
    assert not public.intersection({"buy", "sell", "openOrder", "closeOrder"})


@pytest.mark.asyncio
async def test_connect_authenticates_via_demo_endpoint_and_marks_requested_mode() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake)
    status = await connector.connect()
    assert status.state is ConnectionState.AUTHENTICATED
    assert status.authorized
    assert status.demo_endpoint
    assert status.demo_mode_requested
    assert "demo-api" in fake.connected_url
    assert fake.emit.auth_payload.is_demo == 1


@pytest.mark.asyncio
async def test_only_live_available_otc_assets_can_be_subscribed() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake)
    await connector.connect()
    await connector._MarketDataConnector__on_assets_update(  # noqa: SLF001
        [asset("EURUSD_otc"), asset("EURUSD", otc=False), asset("USDJPY_otc", active=False)],
    )
    assets = await connector.getAvailableAssets()
    assert [item.symbol for item in assets] == ["EURUSD_otc"]
    await connector.subscribeToAsset("EURUSD_otc", period=60)
    assert "EURUSD_otc" in fake.emit.subscribed
    with pytest.raises(ValueError, match="live server catalog"):
        await connector.subscribeToAsset("EURUSD")


@pytest.mark.asyncio
async def test_tick_updates_latest_price_and_current_candle() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake)
    await connector.connect()
    await connector._MarketDataConnector__on_assets_update([asset("EURUSD_otc")])  # noqa: SLF001
    await connector.subscribeToAsset("EURUSD_otc", period=60)
    callback = connector._MarketDataConnector__on_update_close_value  # noqa: SLF001
    await callback(
        [
            SimpleNamespace(asset=SimpleNamespace(value="EURUSD_otc"), timestamp=120.0, value=Decimal("1.2")),
            SimpleNamespace(asset=SimpleNamespace(value="EURUSD_otc"), timestamp=121.0, value=Decimal("1.4")),
        ],
    )
    assert connector.getLatestPrice("EURUSD_otc") == Decimal("1.4")
    assert len(connector.getRealtimeTicks("EURUSD_otc")) == 2
    candle = connector.getCurrentCandle("EURUSD_otc", period=60)
    assert candle is not None
    assert candle.open == Decimal("1.2")
    assert candle.high == Decimal("1.4")
    assert candle.low == Decimal("1.2")
    assert candle.close == Decimal("1.4")
    assert connector.connectionStatus().state is ConnectionState.CONNECTED


@pytest.mark.asyncio
async def test_history_request_returns_server_candles() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake, history_timeout=1)
    await connector.connect()
    await connector._MarketDataConnector__on_assets_update([asset("EURUSD_otc")])  # noqa: SLF001
    task = asyncio.create_task(connector.getHistoricalCandles("EURUSD_otc", period=60, count=10))
    while fake.emit.history_request is None:
        await asyncio.sleep(0)
    response = SimpleNamespace(
        asset=SimpleNamespace(value="EURUSD_otc"),
        period=60,
        data=[
            SimpleNamespace(
                time=60,
                open=Decimal("1.1"),
                high=Decimal("1.3"),
                low=Decimal("1.0"),
                close=Decimal("1.2"),
                volume=12,
            ),
        ],
    )
    await connector._MarketDataConnector__on_history(response)  # noqa: SLF001
    candles = await task
    assert fake.emit.history_request.offset == 10
    assert candles[0].timestamp == 60
    assert candles[0].close == Decimal("1.2")


@pytest.mark.asyncio
async def test_disconnect_clears_authorized_status() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake)
    await connector.connect()
    await connector.disconnect()
    assert connector.connectionStatus().state is ConnectionState.DISCONNECTED
    assert not connector.connectionStatus().authorized
    assert fake.disconnected


@pytest.mark.asyncio
async def test_manual_reconnect_reauthenticates_without_duplicate_connect_handlers() -> None:
    fake = FakeClient()
    connector = MarketDataConnector("local-test-secret", 123, client=fake)
    await connector.connect()
    await connector.disconnect()
    status = await connector.connect()
    assert status.authorized
    assert status.state is ConnectionState.AUTHENTICATED
    assert fake.emit.auth_count == 2
