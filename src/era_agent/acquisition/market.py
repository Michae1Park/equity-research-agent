import json
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from era_agent.corpus import WINDOW_START

log = logging.getLogger(__name__)

TIINGO = "https://api.tiingo.com/tiingo/daily/{ticker}/prices"
FRED = "https://api.stlouisfed.org/fred/series/observations"
ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
REVISED = ("CPIAUCSL", "UMCSENT", "RSFSDP")
UNREVISED = ("DGS10", "DTWEXBGS", "DEXUSEU", "DEXUSUK")
BENCHMARK = "SPY"
PRICE_HISTORY_START = WINDOW_START
ERP_COLUMN = "ERP (T12 m with sustainable payout)"
ERP_DELAY = timedelta(days=3)


def _day_after(day: str) -> str:
    return (date.fromisoformat(day[:10]) + timedelta(days=1)).isoformat()


def fetch_prices(tickers: list[str], raw: Path, token: str, refresh: bool = False) -> list[str]:
    problems = []
    for ticker in [*tickers, BENCHMARK]:
        path = raw / "prices" / f"{ticker}.json"
        if path.exists() and not refresh:
            continue
        response = httpx.get(
            TIINGO.format(ticker=ticker),
            timeout=60,
            params={"startDate": PRICE_HISTORY_START, "format": "json"},
            headers={"Authorization": f"Token {token}"},
        )
        if response.status_code != 200:
            problems.append(f"Tiingo {ticker}: HTTP {response.status_code}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"retrieved_at": _now(), "rows": response.json()}))
        log.info("Prices %s: %d days", ticker, len(response.json()))
    return problems


def fetch_macro(raw: Path, key: str, refresh: bool = False) -> list[str]:
    problems = []
    for series in (*REVISED, *UNREVISED):
        path = raw / "macro" / f"{series}.json"
        if path.exists() and not refresh:
            continue
        params = {
            "series_id": series,
            "api_key": key,
            "file_type": "json",
            "observation_start": PRICE_HISTORY_START,
        }
        if series in REVISED:
            params |= {"realtime_start": PRICE_HISTORY_START, "realtime_end": "9999-12-31"}
        response = httpx.get(FRED, params=params, timeout=60)
        if response.status_code != 200:
            problems.append(f"FRED {series}: HTTP {response.status_code} {response.text[:200]}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"retrieved_at": _now(), **response.json()}))
        log.info("Macro %s: %d observations", series, len(response.json()["observations"]))
    return problems


def fetch_erp(raw: Path, refresh: bool = False) -> list[str]:
    path = raw / "macro" / "ERPbymonth.xlsx"
    if path.exists() and not refresh:
        return []
    response = httpx.get(ERP_URL, timeout=60, follow_redirects=True)
    if response.status_code != 200:
        return [f"Damodaran ERP: HTTP {response.status_code}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    path.with_name(path.name + ".retrieved").write_text(_now())
    return []


def market_rows(raw: Path) -> list[tuple[str, str, float, str]]:
    rows = []
    for path in sorted((raw / "prices").glob("*.json")):
        ticker = path.stem
        for r in json.loads(path.read_text())["rows"]:
            day = r["date"][:10]
            published = day
            for field, name in (
                ("close", "close"),
                ("adjClose", "adj_close"),
                ("volume", "volume"),
            ):
                if r.get(field) is not None:
                    rows.append(
                        (f"px:{ticker}:{name}", day, float(r[field]), published)
                    )
    for path in sorted((raw / "macro").glob("*.json")):
        series = path.stem
        for o in json.loads(path.read_text())["observations"]:
            if o["value"] in (".", ""):
                continue
            published = o["realtime_start"] if series in REVISED else _day_after(o["date"])
            rows.append((f"macro:{series}", o["date"], float(o["value"]), published))
    erp = raw / "macro" / "ERPbymonth.xlsx"
    if erp.exists():
        rows += erp_rows(erp)
    from era_agent.acquisition.crosscheck import rows as crosscheck_rows

    return rows + crosscheck_rows(raw)


def erp_rows(path: Path) -> list[tuple[str, str, float, str]]:
    import warnings

    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sheet = openpyxl.load_workbook(path, data_only=True)["Historical ERP"]
    header, *body = list(sheet.iter_rows(values_only=True))
    column = header.index(ERP_COLUMN)
    out = []
    for row in body:
        month, value = row[0], row[column]
        if isinstance(month, datetime) and isinstance(value, int | float):
            out.append(
                (
                    "erp:damodaran",
                    month.date().isoformat(),
                    float(value),
                    (month.date() + ERP_DELAY).isoformat(),
                )
            )
    return out


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
