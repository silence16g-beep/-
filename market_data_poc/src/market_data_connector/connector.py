from __future__ import annotations

import asyncio
import math
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pocket_option.models import LoadHistoryPeriodFastResponse, UpdateAssetItem, UpdateCloseValueItem


class ConnectionState(StrEnum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    AUTHENTICATING = "authenticating"
    AUTHENTICATED = "authenticated"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ConnectionStatus:
    state: ConnectionState
    authorized: bool
    demo_endpoint: bool
    demo_mode_requested: bool
    error: str | None = None


@dataclass(frozen=True, slots=True)
class AssetInfo:
    symbol: str
    label: str
    is_otc: bool
    is_available: bool
    server_id: int


@dataclass(frozen=True, slots=True)
class Tick:
    asset: str
    timestamp: float
    price: Decimal
    received_at: datetime

    @property
    def server_time(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, tz=UTC)


@dataclass(frozen=True, slots=True)
class Candle:
    asset: str
    timestamp: float
    timeframe: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None = None

    @property
    def time(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, tz=UTC)


class MarketDataConnector:
    """Narrow read-only facade over the unofficial Pocket Option SDK.

    This facade intentionally provides no order, balance, or account-management
    methods. It connects only to the SDK's demo endpoint and sends isDemo=1.
    Pocket Option's documented success-auth payload does not independently
    attest the account mode; callers must not treat the requested mode as proof.
    """

    def __init__(
        self,
        session: str,
        uid: int,
        *,
        client: Any | None = None,
        auth_timeout: float = 20.0,
        history_timeout: float = 15.0,
        tick_limit: int = 5000,
    ) -> None:
        if not session or not session.strip():
            raise ValueError("A local session credential is required.")
        if uid <= 0:
            raise ValueError("UID must be a positive integer.")
        if auth_timeout <= 0 or history_timeout <= 0 or tick_limit <= 0:
            raise ValueError("Timeouts and tick_limit must be positive.")

        self.__session = session
        self.__uid = uid
        self.__auth_timeout = auth_timeout
        self.__history_timeout = history_timeout
        self.__tick_limit = tick_limit
        self.__client = client
        self.__auth_data: Any | None = None
        self.__state = ConnectionState.DISCONNECTED
        self.__error: str | None = None
        self.__authorized = False
        self.__demo_endpoint_selected = False
        self.__demo_mode_requested = False
        self.__intentional_disconnect = False
        self.__handlers_registered = False
        self.__assets: dict[str, AssetInfo] = {}
        self.__ticks: dict[str, deque[Tick]] = defaultdict(lambda: deque(maxlen=tick_limit))
        self.__subscriptions: dict[str, int] = {}
        self.__history_waiters: dict[tuple[str, int], asyncio.Future[list[Candle]]] = {}
        self.__history: dict[tuple[str, int], list[Candle]] = {}
        self.__current_candles: dict[tuple[str, int], Candle] = {}
        self.__assets_updated = asyncio.Event()

    async def connect(self) -> ConnectionStatus:
        if self.__state in {
            ConnectionState.CONNECTING,
            ConnectionState.AUTHENTICATING,
            ConnectionState.CONNECTED,
            ConnectionState.RECONNECTING,
        }:
            return self.connectionStatus()

        try:
            from pocket_option import PocketOptionClient
            from pocket_option.constants import Regions
            from pocket_option.models import AuthorizationData
        except ImportError as exc:
            self.__state = ConnectionState.ERROR
            self.__error = "Install this PoC with its pinned SDK dependency first."
            raise RuntimeError(self.__error) from exc

        self.__state = ConnectionState.CONNECTING
        self.__error = None
        self.__authorized = False
        self.__demo_endpoint_selected = True
        self.__demo_mode_requested = False
        self.__intentional_disconnect = False
        self.__assets_updated.clear()

        # The SDK defaults to ssl_verify=True; force it explicitly.
        self.__client = self.__client or PocketOptionClient(
            logger=False,
            socketio_logger=False,
            engineio_logger=False,
            ssl_verify=True,
            reconnection=True,
            reconnection_attempts=0,
            reconnection_delay=1,
            reconnection_delay_max=8,
            filter_events_log=["updateStream"],
        )
        self.__auth_data = AuthorizationData.model_validate(
            {
                "session": self.__session,
                "isDemo": 1,
                "uid": self.__uid,
                "platform": 2,
                "isFastHistory": True,
                "isOptimized": True,
            },
        )
        self.__demo_mode_requested = True
        self.__register_handlers()
        try:
            await self.__client.connect(Regions.DEMO)
            await asyncio.wait_for(self.__client.authorized_event.wait(), timeout=self.__auth_timeout)
        except Exception as exc:
            self.__state = ConnectionState.ERROR
            self.__authorized = False
            # Avoid propagating SDK exception details that may contain request metadata.
            self.__error = f"Connection or authorization failed ({type(exc).__name__})."
            try:
                await self.__client.disconnect()
            except Exception as cleanup_exc:
                self.__error += f" Cleanup failed ({type(cleanup_exc).__name__})."
            raise RuntimeError(self.__error) from exc

        self.__authorized = True
        if self.__state is not ConnectionState.CONNECTED:
            self.__state = ConnectionState.AUTHENTICATED
        self.__error = None
        return self.connectionStatus()

    async def disconnect(self) -> None:
        self.__intentional_disconnect = True
        self.__authorized = False
        if self.__client is not None:
            await self.__client.disconnect()
        self.__state = ConnectionState.DISCONNECTED

    def connectionStatus(self) -> ConnectionStatus:
        return ConnectionStatus(
            state=self.__state,
            authorized=self.__authorized,
            demo_endpoint=self.__demo_endpoint_selected,
            demo_mode_requested=self.__demo_mode_requested,
            error=self.__error,
        )

    async def getAvailableAssets(self, *, timeout: float = 15.0) -> list[AssetInfo]:
        self.__require_authorized()
        if not self.__assets:
            await asyncio.wait_for(self.__assets_updated.wait(), timeout=timeout)
        return sorted(
            (asset for asset in self.__assets.values() if asset.is_otc and asset.is_available),
            key=lambda asset: asset.symbol,
        )

    async def subscribeToAsset(self, symbol: str, *, period: int = 60) -> None:
        self.__require_authorized()
        asset = self.__assets.get(symbol)
        if asset is None or not asset.is_otc or not asset.is_available:
            raise ValueError("Subscribe only to an available OTC symbol from the live server catalog.")
        if period <= 0:
            raise ValueError("Candle period must be positive.")

        from pocket_option.models import Asset as SdkAsset
        from pocket_option.models import ChangeAssetRequest

        sdk_asset = SdkAsset(symbol)
        await self.__client.emit.subscribe_to_asset(sdk_asset)
        await self.__client.emit.change_asset(ChangeAssetRequest(asset=sdk_asset, period=period))
        self.__subscriptions[symbol] = period

    async def unsubscribeFromAsset(self, symbol: str) -> None:
        self.__require_authorized()
        if symbol not in self.__subscriptions:
            return

        from pocket_option.models import Asset as SdkAsset

        sdk_asset = SdkAsset(symbol)
        await self.__client.emit.unsubscribe_from_asset(sdk_asset)
        await self.__client.emit.unsubscribe_for_market_sentiment(sdk_asset)
        self.__subscriptions.pop(symbol, None)

    def getRealtimeTicks(self, symbol: str, *, limit: int = 100) -> list[Tick]:
        if limit <= 0:
            raise ValueError("limit must be positive.")
        return list(self.__ticks.get(symbol, ()))[-limit:]

    async def getHistoricalCandles(
        self,
        symbol: str,
        *,
        period: int = 60,
        count: int = 100,
    ) -> list[Candle]:
        self.__require_authorized()
        asset = self.__assets.get(symbol)
        if asset is None or not asset.is_otc or not asset.is_available:
            raise ValueError("History can only be requested for an available OTC symbol from the live catalog.")
        if period <= 0 or count <= 0:
            raise ValueError("period and count must be positive.")

        from pocket_option.models import Asset as SdkAsset
        from pocket_option.models import LoadHistoryPeriodRequest

        key = (symbol, period)
        if key in self.__history_waiters:
            raise RuntimeError("A history request for this symbol and period is already pending.")

        loop = asyncio.get_running_loop()
        future: asyncio.Future[list[Candle]] = loop.create_future()
        self.__history_waiters[key] = future
        try:
            await self.__client.emit.load_history_period(
                LoadHistoryPeriodRequest(
                    asset=SdkAsset(symbol),
                    index=None,
                    time=time.time(),
                    offset=count,
                    period=period,
                ),
            )
            return await asyncio.wait_for(future, timeout=self.__history_timeout)
        finally:
            self.__history_waiters.pop(key, None)

    def getLatestPrice(self, symbol: str) -> Decimal | None:
        ticks = self.__ticks.get(symbol)
        return ticks[-1].price if ticks else None

    def getLastUpdateTime(self, symbol: str) -> datetime | None:
        ticks = self.__ticks.get(symbol)
        return ticks[-1].received_at if ticks else None

    def getCurrentCandle(self, symbol: str, *, period: int = 60) -> Candle | None:
        return self.__current_candles.get((symbol, period))

    def __register_handlers(self) -> None:
        if self.__handlers_registered:
            return
        self.__client.on.connect(self.__on_socket_connect)
        self.__client.on.disconnect(self.__on_disconnect)
        self.__client.on.success_auth(self.__on_success_auth)
        self.__client.on.assets_update(self.__on_assets_update)
        self.__client.on.update_close_value(self.__on_update_close_value)
        self.__client.on.load_history_period_fast(self.__on_history)
        self.__handlers_registered = True

    async def __on_socket_connect(self) -> None:
        self.__state = ConnectionState.AUTHENTICATING
        await self.__client.emit.auth(self.__auth_data)

    async def __on_disconnect(self) -> None:
        self.__authorized = False
        if self.__intentional_disconnect:
            self.__state = ConnectionState.DISCONNECTED
        else:
            self.__state = ConnectionState.RECONNECTING

    async def __on_success_auth(self, _event: Any) -> None:
        self.__authorized = True
        self.__state = ConnectionState.AUTHENTICATED
        self.__error = None
        for symbol, period in tuple(self.__subscriptions.items()):
            await self.subscribeToAsset(symbol, period=period)

    async def __on_assets_update(self, items: Iterable[UpdateAssetItem]) -> None:
        self.__assets = {
            item.asset.value: AssetInfo(
                symbol=item.asset.value,
                label=item.label,
                is_otc=item.is_otc,
                is_available=item.active,
                server_id=item.id,
            )
            for item in items
        }
        self.__assets_updated.set()

    async def __on_update_close_value(self, items: Iterable[UpdateCloseValueItem]) -> None:
        for item in items:
            tick = Tick(
                asset=item.asset.value,
                timestamp=float(item.timestamp),
                price=Decimal(item.value),
                received_at=datetime.now(UTC),
            )
            self.__ticks[tick.asset].append(tick)
            period = self.__subscriptions.get(tick.asset)
            if period:
                self.__update_current_candle(tick, period)
                if self.__authorized:
                    self.__state = ConnectionState.CONNECTED

    async def __on_history(self, response: LoadHistoryPeriodFastResponse) -> None:
        symbol = response.asset.value
        candles = [
            Candle(
                asset=symbol,
                timestamp=float(item.time),
                timeframe=response.period,
                open=Decimal(item.open),
                high=Decimal(item.high),
                low=Decimal(item.low),
                close=Decimal(item.close),
                volume=item.volume,
            )
            for item in response.data
        ]
        key = (symbol, response.period)
        self.__history[key] = candles
        future = self.__history_waiters.get(key)
        if future is not None and not future.done():
            future.set_result(candles)

    def __update_current_candle(self, tick: Tick, period: int) -> None:
        bucket = math.floor(tick.timestamp / period) * period
        key = (tick.asset, period)
        candle = self.__current_candles.get(key)
        if candle is None or candle.timestamp != bucket:
            self.__current_candles[key] = Candle(
                asset=tick.asset,
                timestamp=bucket,
                timeframe=period,
                open=tick.price,
                high=tick.price,
                low=tick.price,
                close=tick.price,
            )
            return

        self.__current_candles[key] = Candle(
            asset=tick.asset,
            timestamp=bucket,
            timeframe=period,
            open=candle.open,
            high=max(candle.high, tick.price),
            low=min(candle.low, tick.price),
            close=tick.price,
        )

    def __require_authorized(self) -> None:
        if not self.__authorized or self.__state not in {
            ConnectionState.AUTHENTICATED,
            ConnectionState.CONNECTED,
        }:
            raise RuntimeError("No authorized demo-endpoint connection.")
