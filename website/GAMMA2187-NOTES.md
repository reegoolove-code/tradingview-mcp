# gamma.2187.io: what it does and what Nabd took from it

Checked on 2026-12-12.

## How the site works

- A single React page (Create React App) using Plotly charts. There is no login and no server API of its own.
- On load it downloads two CSV files from a public S3 bucket: `spy_qqq_combined_data.csv` and `spx_ndx_combined_data.csv`.
  - Columns: symbol, strike, call/put gamma, call/put IV, call/put open interest, underlying price, time, and a last-update timestamp.
  - About 40 strikes per symbol, same-day (0DTE) options only.
- The browser keeps a 5-minute cache in localStorage. The page itself never refreshes: the "frequent updates" happen because the bucket's CSV files are rewritten during the session (the last one was written at 15:28 ET), and a reload picks up the new file.
- What it shows:
  - Four bar charts (SPY, QQQ, SPX, NDX) of net GEX per strike, green or red.
  - The largest positive and largest negative strikes, each marked with an arrow and a circle.
  - The total GEX in $M.
  - The spot price as a vertical line.
  - The time of the last update.
- It has a slider from −5 to +5 SPY dollars (×10 for SPX, ×40 for NDX). The slider recomputes Black-Scholes gamma at the shifted price with T = 1/365.
- It does not show the gamma flip, a GEX curve, an intraday history, or any explanation.

## What Nabd added (its own code and design, no data or code taken from that site)

All of these are on `gamma.html`:

1. **Test a price slider.** It moves price by ±3 big strikes (±150 SPX, ±750 NDX, ±15 SPY). As the slider moves, these update:
   - total GEX, the call wall and put wall, and the regime at the test price
   - a plain-language sentence explaining it, including whether the test price is across the flip
   - a marker on the curve
2. **Intraday view.** The call wall, put wall and flip as step lines over the price, with total GEX as bars underneath. The values are recalculated at every 5-minute close.
3. **All indices view.** SPX, NDX and SPY side by side, showing net GEX per strike, the top + and top − strikes, the total and the flip. In live mode only the symbols enabled on the server appear.
4. **Symbol switcher** on the gamma page (`#spx`, `#ndx`, `#spy`).
5. **Freshness line.** It says how many seconds ago the numbers last changed and how often they are recalculated: every 1 s on the live server, which pushes over a WebSocket, and every 2 s in the demo. When the market is closed it says the numbers are frozen at the last close.

The live server already pushes the whole chain every second, which is faster than polling a CSV.
