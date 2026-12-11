# Analysis of rasedspx.com (read on 11 Dec 2026)

Rased SPX (راصد SPX) is a Saudi subscription platform for S&P 500 options analysis. It is a registered company: the footer shows a commercial registration number and a VAT number. The site is Arabic only, right to left, with a dark theme.

## 1. Technology

| Part | What they use |
|---|---|
| Server | Python **Flask**, rendering Jinja templates. The 404 page is Flask's default page. |
| Pages | Server-rendered HTML. Each page carries the same header, footer and notification code inline. |
| Styling | One shared `/static/css/global.css` (about 9 KB), plus a large inline `<style>` block on each page. No CSS framework. |
| Font | IBM Plex Sans Arabic (Google Fonts), weights 300–700. |
| Scripts | Plain JavaScript. `/static/js/global.js` (about 3 KB) runs the user menu, the Riyadh clock and the policy pop-ups. |
| Charts | **D3.js 7.8.5** from cdnjs, on the gamma chart page. |
| Live data | A **WebSocket** for gamma data, authorised by a short-lived token from `/api/gamma-token`. The SPX price is polled every second from `/api/spx-liquidity-price`. The code comments say the price comes from Interactive Brokers (IBKR). Updates pause when the tab is hidden. |
| Accounts | Server sessions. `/dashboard`, `/ndx`, `/stocks` and `/spx-liquidity` redirect to `/login?next=…`. |
| Ads | Ad slots are loaded from `/api/ads-config`: top banner (728×90), bottom banner, two side slots (160×300) and the hero background image. |
| SEO | Meta description, keywords, Open Graph tags and a canonical URL. No robots.txt (it returns 404). |

### Public API endpoints seen in their pages
`/api/plans`, `/api/ads-config`, `/api/notifications`, `/api/notifications/{id}/read`, `/api/news-today`, `/api/gamma-token`, `/api/spx-liquidity-price`

## 2. Design system

- **Colours:**
  - background `#0a0e1a`, surfaces `#0f1628` and `#111827`, borders `#1e2d4a`
  - accent cyan `#00c8ff`, green `#00ff9d`, red `#ff4560`, yellow `#f59e0b`, purple `#a78bfa`
  - text `#e2e8f0`, muted text `#64748b`
- **Signature effects:**
  - a cyan-to-green gradient on the logo and on the second line of the headline
  - soft radial glows behind the hero
  - pill-shaped badges
  - cards with rounded corners (16px) that lift 3px on hover
- **Buttons:**
  - primary is a cyan gradient with black text and a cyan glow
  - secondary is a translucent outline
- **Icons:** emoji throughout (📊 🐋 🎯 ⚡ 🧠 📈).
- **Layout:** content up to 1200px wide, plus a 160px ad column on wide screens. Sticky 62px header. Breakpoints at 960px, 768px and 640px.

## 3. Shared parts on every page

1. **Header:**
   - a drop-down "main menu" button
   - a centred gradient logo "⚡ راصد SPX"
   - a live clock on Riyadh time
   - Login and Register buttons
   - for signed-in users, a notification bell with an unread badge (refreshed every 60 seconds) and a user menu
2. **Menu items:**
   - Home
   - SPX monitor
   - Nasdaq monitor
   - Stocks monitor
   - SPX heat map
   - SPX gamma chart
   - Today's economic news
   - US market holidays
   - Education
   - Telegram community
   - Contact
3. **Mobile menu:** a full-width list that opens from a ☰ button.
4. **Notification pop-up:** each item has a coloured type label, title, body and date, and is marked read on open.
5. **Telegram banner:** a dismissible blue bar.
6. **Footer:**
   - the brand name
   - links to privacy, terms and disclaimer
   - Telegram, email and WhatsApp icons
   - copyright, the registration numbers and "information is guidance only"

## 4. Pages

| Path | Access | Content |
|---|---|---|
| `/` | Public | Home page, described in section 5. |
| `/dashboard` | Members | The main SPX monitor. Features named on the home page: GEX curve, large-trade detection (ITM/OTM), magnet and target levels, a "smart" market read, and VIX, dollar, gold and oil. |
| `/ndx` | Members | The same monitor for the Nasdaq 100. |
| `/stocks` | Members | The monitor for single stocks. |
| `/spx-liquidity` | Members | A liquidity heat map of SPX by strike and time. |
| `/gammalive` | Public, 20 minutes delayed | A D3 gamma curve for **same-day expiry (0DTE)** contracts: positive GEX in green (stability), negative in red (volatility). Shows the current price, flip point, total GEX and expiry date. Subscribers also get a "Flow Score" with a confidence %, and the curve live. |
| `/news` | Public | Today's US economic calendar in Arabic, on Saudi time. Each event has counts by impact (high, medium, low), filters by impact and type, forecast, previous and actual values, and an expandable "effect on SPX, gold, dollar and oil" note. Data comes from `/api/news-today`. |
| `/holidays` | Public | NYSE and Nasdaq holidays for 2026 and 2027. Includes a countdown to the next closure, Saudi and New York clocks, full-day and early-close tags, and past days marked done. |
| `/education` | Public | Three levels of options lessons: beginner (calls and puts, basic terms), intermediate (Greeks, IV, VIX, open interest and volume) and advanced (options flow, GEX, institutional activity, risk). |
| `/register` | Public | Username, email (only Gmail, Hotmail, Yahoo, Outlook, Live, iCloud and MSN accepted), mobile number with Gulf and Arab country codes, password rules and a simple maths captcha. |
| `/login`, `/contact`, `/privacy`, `/terms`, `/disclaimer` | Public | Login, contact (WhatsApp, Telegram, email, support hours 5:30 pm to midnight Riyadh time) and legal pages. |

## 5. Home page, top to bottom

1. A top ad banner.
2. **Hero:**
   - badge "🔴 live data · professional analysis"
   - headline "Read the market / before it moves", with the second line in gradient
   - a paragraph about tracking liquidity flows and market-maker positions in options
   - buttons "🚀 Start free" and "Login"
3. **Stats bar:** 24/5 monitoring · 1s detection of market-maker positions · 1s updates · 100% real data.
4. **Features (3×2 grid):** GEX curve · large trades · magnet and target levels · real-time price outside regular hours · smart market read · key indicators.
5. **How to start:** 1 register, 2 subscribe, 3 follow the market.
6. **Pricing:** the section is in the template but empty in the HTML. Prices come from `/api/plans`: free 0, 2-day trial, 30 days 200, 90 days 500, 180 days 800. The currency is presumably SAR.
7. **Data partners:** CBOE, Interactive Brokers, COMEX, NYMEX, NYSE.
8. A bottom ad banner, then the footer.

## 6. How their main feature works (inferred)

1. The server pulls the SPX options chain and the index price from a broker or data feed (IBKR).
2. It computes **gamma exposure per strike**: gamma × open interest × 100 × spot² × 0.01, with calls positive and puts negative. It then finds the **flip strike**, where the cumulative GEX changes sign.
3. Results go to the browser over a WebSocket. Free users get a copy 20 minutes old.
4. D3 draws the curve. The browser polls the price once a second.

## 7. Weak points worth doing better

- **Slow pages:** every page repeats about 15 KB of inline header, footer and notification CSS and JS, so pages are heavy and can't be cached.
- **Screen readers:** emoji as icons, and many interactive elements are `div`s with `onclick` that a screen reader can't use.
- **Contrast:** muted text `#64748b` on `#0a0e1a` is low contrast at 11–13px.
- **Unescaped ad links:** the ad banners use the link and image values from the server without escaping them. Their notification code does escape.
- **Weak trust signals:** the pricing section is empty in the HTML, there's no robots.txt or sitemap, and the "100% real data" and "partners" claims have nothing to back them.
- **Arabic only:** an English version would widen the audience.
