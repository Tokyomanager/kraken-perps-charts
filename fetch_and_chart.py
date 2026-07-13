#!/usr/bin/env python3
"""Fetch Kraken perpetual futures OHLCV data and generate price charts."""

import os
import time
import datetime
import json
import ccxt
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from pathlib import Path

OUT_DIR = Path(__file__).parent
CHARTS_DIR = OUT_DIR / "charts"
CHARTS_DIR.mkdir(exist_ok=True)

SINCE_DAYS = 91  # ~3 months


def get_since_ms():
    dt = datetime.datetime.utcnow() - datetime.timedelta(days=SINCE_DAYS)
    return int(dt.timestamp() * 1000)


def slugify(symbol: str) -> str:
    return symbol.replace("/", "_").replace(":", "_")


def fetch_markets():
    ex = ccxt.krakenfutures()
    markets = ex.load_markets()
    perps = [
        k for k, v in markets.items()
        if v.get("type") == "swap" and v.get("linear") is True and v.get("settle") == "USD"
    ]
    return ex, sorted(perps)


def fetch_ohlcv(ex, symbol: str, since_ms: int):
    try:
        data = ex.fetch_ohlcv(symbol, "1d", since=since_ms, limit=200)
        if not data:
            return None, "no data returned"
        df = pd.DataFrame(data, columns=["ts", "open", "high", "low", "close", "volume"])
        df["date"] = pd.to_datetime(df["ts"], unit="ms")
        return df, None
    except Exception as e:
        return None, str(e)


def make_chart(symbol: str, df: pd.DataFrame, out_path: Path):
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(10, 5))

    ax.plot(df["date"], df["close"], color="#00d4ff", linewidth=1.5, label="Close")
    ax.fill_between(df["date"], df["low"], df["high"], alpha=0.15, color="#00d4ff")

    base = symbol.split("/")[0]
    ax.set_title(f"{symbol}", fontsize=14, fontweight="bold", color="white", pad=10)
    ax.set_xlabel("Date", fontsize=10, color="#aaaaaa")
    ax.set_ylabel("Price (USD)", fontsize=10, color="#aaaaaa")
    ax.tick_params(colors="#aaaaaa", labelsize=8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    plt.xticks(rotation=30, ha="right")

    for spine in ax.spines.values():
        spine.set_edgecolor("#333333")

    ax.grid(True, linestyle="--", alpha=0.2, color="#555555")

    # Price annotation
    last_price = df["close"].iloc[-1]
    ax.annotate(
        f"${last_price:,.4f}" if last_price < 1 else f"${last_price:,.2f}",
        xy=(df["date"].iloc[-1], last_price),
        xytext=(-60, 10),
        textcoords="offset points",
        fontsize=9,
        color="#ffdd57",
        arrowprops=dict(arrowstyle="->", color="#ffdd57", lw=0.8),
    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight", facecolor="#111111")
    plt.close(fig)


def build_html(charted: list[dict], failed: list[dict], gen_date: str):
    rows = ""
    for item in charted:
        fname = item["file"]
        sym = item["symbol"]
        last = item["last_price"]
        price_str = f"${last:,.4f}" if last < 1 else f"${last:,.2f}"
        rows += f"""
        <div class="card">
          <a href="charts/{fname}" target="_blank">
            <img src="charts/{fname}" alt="{sym}" loading="lazy">
          </a>
          <div class="label">{sym}<span class="price">{price_str}</span></div>
        </div>"""

    fail_rows = ""
    if failed:
        fail_rows = "<details><summary>Failed symbols (" + str(len(failed)) + ")</summary><ul>"
        for f in failed:
            fail_rows += f"<li><b>{f['symbol']}</b>: {f['reason']}</li>"
        fail_rows += "</ul></details>"

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kraken Perpetual Futures — Last 3 Months</title>
<style>
  :root {{
    --bg: #0d0d0d;
    --card: #1a1a2e;
    --text: #e0e0e0;
    --accent: #00d4ff;
    --price: #ffdd57;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--text); font-family: system-ui, sans-serif; padding: 16px; }}
  h1 {{ text-align: center; color: var(--accent); font-size: clamp(1.1rem, 4vw, 1.8rem); margin-bottom: 4px; }}
  .meta {{ text-align: center; color: #888; font-size: 0.8rem; margin-bottom: 20px; }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 14px;
  }}
  .card {{
    background: var(--card);
    border-radius: 10px;
    overflow: hidden;
    border: 1px solid #222;
    transition: transform 0.15s;
  }}
  .card:hover {{ transform: translateY(-2px); }}
  .card img {{ width: 100%; display: block; }}
  .label {{
    padding: 8px 10px;
    font-size: 0.82rem;
    font-weight: 600;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .price {{ color: var(--price); font-size: 0.78rem; }}
  details {{ margin-top: 24px; color: #aaa; font-size: 0.8rem; }}
  details summary {{ cursor: pointer; color: #ff6b6b; margin-bottom: 8px; }}
  details ul {{ padding-left: 18px; line-height: 1.8; }}
</style>
</head>
<body>
<h1>Kraken Perpetual Futures — Last 3 Months</h1>
<p class="meta">Generated {gen_date} UTC &nbsp;·&nbsp; {len(charted)} contracts charted</p>
<div class="grid">{rows}
</div>
{fail_rows}
</body>
</html>"""
    return html


def main():
    print("Loading Kraken futures markets...")
    ex, perps = fetch_markets()
    print(f"Found {len(perps)} linear USD perpetual swaps")

    since_ms = get_since_ms()
    gen_date = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")

    charted = []
    failed = []

    for i, symbol in enumerate(perps, 1):
        slug = slugify(symbol)
        out_path = CHARTS_DIR / f"{slug}.png"
        print(f"[{i}/{len(perps)}] {symbol}", end=" ... ", flush=True)

        df, err = fetch_ohlcv(ex, symbol, since_ms)
        if err:
            print(f"FAILED: {err}")
            failed.append({"symbol": symbol, "reason": err})
            time.sleep(0.2)
            continue

        make_chart(symbol, df, out_path)
        last_price = float(df["close"].iloc[-1])
        charted.append({"symbol": symbol, "file": f"{slug}.png", "last_price": last_price})
        print(f"OK (${last_price:,.2f}, {len(df)} candles)")
        time.sleep(0.15)  # gentle rate limiting

    # Build index.html
    html = build_html(charted, failed, gen_date)
    (OUT_DIR / "index.html").write_text(html, encoding="utf-8")

    # Save summary JSON
    summary = {"charted": len(charted), "failed": len(failed), "gen_date": gen_date,
                "failed_list": failed}
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2))

    print(f"\n=== DONE ===")
    print(f"Charted: {len(charted)} | Failed: {len(failed)}")
    print(f"Output: {OUT_DIR}")


if __name__ == "__main__":
    main()
