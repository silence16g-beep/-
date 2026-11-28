# Market Data PoC

This is a Python proof of concept inside the existing `silence16g-beep/-` repository. It is not the Android app and does not replace the existing web interface. The root repository now contains an Android UI and an independent Kotlin indicator module, but no live Pocket Option source has been integrated into that app.

It uses the MIT-licensed `lordralinc/pocket_option` SDK, pinned to commit `799ae3845a8afa0c82a0b1f63eba29ad9ff4c062` (SDK version 0.4.0). The integration is a narrow read-only facade; it exposes no order, balance, or account-management methods. The underlying SDK itself contains trading APIs, but this PoC does not call or expose them.

## Important limitations

- The SDK is unofficial and uses an undocumented Pocket Option interface. Its MIT license grants rights to the SDK code, not authorization to access the platform.
- The SDK expects a session credential and UID. Enter them only on your own trusted device, through the hidden terminal prompt. The application does not discover browser credentials, save them, print them, or write them to the journal. Do not provide credentials in chat or commit them.
- The client always selects the SDK's demo endpoint and sends the SDK's demo flag. The SDK's `successauth` event does not independently attest account mode. Therefore the PoC reports the requested demo endpoint/mode but cannot guarantee server-side demo-only enforcement.
- No real connection or market data is claimed until run with a valid session and reviewed against live output. The host repository contains no Android/Gradle app.
- Use only if your account and the platform's terms authorize this access. If the only available credential was obtained in a way that is not authorized by the platform, do not use it.

## Install

Python 3.13 or newer is required by the pinned SDK.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
```

The dependency is fetched from the pinned public Git commit; no paid API or subscription is used.

## Run a live check

```bash
tochka-market-data --duration-seconds 600
```

The CLI asks for UID and session credential locally; session input is hidden. The facade distinguishes transport/authorization from a data-connected state: it reports `authenticated` after SDK `successauth` and reaches `connected` only after receiving a tick for a subscribed asset. It then lists OTC assets received from the server, requires choosing a symbol from that live list, subscribes, requests server history, and records observed ticks to `market-data-ticks.jsonl`. The journal contains asset, server timestamp, local UTC receipt time, and price only; it never includes authentication fields.

The default test duration is ten minutes. The summary distinguishes the SDK authorization event, history response, tick count, price changes, latest timestamp, and current candle. No successful test should be inferred before it has completed with live data.

Automatic SDK reconnect is enabled. A reconnect reauthorizes and restores the remembered asset subscriptions. The CLI additionally performs a controlled disconnect/reconnect and waits for a new tick; this does not simulate or prove recovery from an unplanned network failure.

## Tests

```bash
pytest
```

Unit tests use an in-memory fake SDK client only to validate the facade contract, state mapping, OTC filtering, and candle aggregation. They do not simulate or claim a live connection. Live validation requires authorized local credentials and cannot be performed from this checkout.
