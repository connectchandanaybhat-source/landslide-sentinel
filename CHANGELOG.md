# Changes in v12 (one login page, three roles, administrator approval)

- **One login page with three tabs: Resident, Authority, Admin.** The account must belong to the tab chosen (a clear message if not). Demo logins are shown under the form while demo data is on.
- **Residents are free.** Anyone can create a resident account at once, or use the app without logging in. No approval.
- **Authorities need approval.** *Request authority access* asks for a username, password and the office or department. The account starts as **waiting**. Until an administrator approves it, the server treats it as a resident: it cannot publish rainfall, send alerts or close alerts (the page says why). The same login session switches to full authority the moment the admin approves, and the page notices within about 45 seconds.
- **Admin page:** "Waiting for approval" list with Approve / Reject (shows the office name), an accounts table with status, and the activity log. A rejected account is logged out at once and cannot log in. Changing a role there also approves it. Admin accounts cannot be created from the login page.
- **Demo data for each role:** `resident` follows two places and has confirmed alerts; `authority` / `auth123` is approved and has sent the demo alerts and rainfall; `admin` / `admin123` sees a pending request from `kalpetta_office` / `office123` and ten earlier entries in the activity log. `python manage.py demo-clear` removes them all.
- Old databases are upgraded automatically (existing accounts stay approved).
- Tests: 63 -> 83 checks.

# Changes in v11 (demo data, 2026 rainfall, PDF reports)

**Demonstration data (switch off with `SENTINEL_DEMO=0`)**
- On the first start with an empty database the app adds: 5 alerts (Info, Moderate, High, Critical, and one closed), a 3-day history of published rainfall, an offline automatic rainfall reading (15 days, six weather points, 3-day outlook) and two followed places (Meppadi, Chooralmala) for the `resident` account. Everything is marked DEMO (`[DEMO]` in alert titles, "DEMO data" tags on the rainfall page, "authority (demo)" as publisher).
- On later starts the demo readings are refreshed so they are never old. A real Open-Meteo reading replaces the demo reading as soon as one arrives.
- `python manage.py demo` adds it by hand; `python manage.py demo-clear` removes it.

**Rainfall page takes 2026**
- New file `data/rain_2026_demo.csv` (1 Jan to 8 Dec 2026, **demonstration values, not measured**; made by `build/make_demo_2026.py` from the patterns of the real 2015-2025 years, with a Watch spell in late June and a Warning spell at the end of July). Replace it with real IMD values (same two columns `date,mm`) and nothing else needs to change.
- Replay accepts dates up to the end of the file and says when the day is demo data. "Wettest 3 days of 2026 (demo data)" is in the notable list.
- New card **Rainfall by year**: monthly rain against the 2015-2025 average, Watch/Warning day counts and the five wettest days; works for every year with data.
- The Watch (90th) and Warning (97th) cut-offs are still worked out from the real 2015-2025 years only, so 2026 cannot move them (they still match `evidence.json`).

**Download report (PDF)**
- *Check a place*: the spot report has a **Download report (PDF)** button (risk level, safety action, ground facts, reasons, rainfall status, 3 x 3 table, nearby landslides, active alerts).
- *Rainfall*: **Download rainfall report (PDF)** (status in use, 15-day chart with forecast, weather points, publications, and the year chosen in *Rainfall by year*).
- New routes `/api/report/point.pdf` and `/api/report/rainfall.pdf`; new dependency `reportlab`.

**Tests**: 47 -> 63 checks.

# Changes in v10 (rainfall safety fix)

**Old or averaged data could hide heavy rain. Fixed.**
- Before: a published status (even a Normal one, even 40 hours old) beat a newer automatic reading; when both were old, the published one won even if the automatic one showed Warning. The district-wide status used the average of six weather points, which could hide one very wet point.
- Now: fresh readings are compared and the higher state wins. If all are old, the higher one is still shown, marked old. District-wide uses the wettest weather point; a clicked spot uses the nearest.
- A published status counts as old if it was entered more than 24 h ago OR its totals are for a date more than 2 days back.
- The chip, map report, Rainfall page and assistant say when another reading shows heavier rain ("hidden_risk", "other_readings" in the API).
- Smoke test: fixed a test password that broke the suite (7 characters vs the 8-character rule); 43 -> 47 checks.
- Rain history data (`data/rain_daily.csv`) re-checked against `raw/`: values agree; 2020 is absent from the IMD extract (kept as a gap, never filled with zeros) and the Watch/Warning cut-offs match `evidence.json`.

# Changes in v7

**Map: detailed report on every click**
- Place name (nearest town) and coordinates, combined risk, recommended safety action, elevation, slope angle (with a plain word: gentle to very steep), terrain susceptibility with reasons, current rainfall status and its source, the five closest mapped landslides (distance, direction, year, kind) drawn on the map, and any active alerts for that spot.

**Rainfall monitoring**
- Automatic readings every 3 hours, kept apart from authority-published rainfall and labelled "not reviewed". A fresh published status always wins; otherwise a fresh automatic one is used; old readings are marked old.
- Per-point totals (six weather points); a clicked spot uses the nearest. 15-day chart, 3-day forecast, trend (rising, steady, easing), history of publications, monitor health and last error.

**Notifications**
- Residents follow places with a distance; alerts carry a place and distance (or the whole district). Each person sees only relevant alerts, with the reason. Minimum level setting, "show other places" switch, bell with count, banner for High and Critical, optional browser pop-ups. Authorities see how many followers an alert reaches. Old databases are upgraded automatically.

**Assistant**
- Answers only from the app's data. Offline rules by default; Claude when `ANTHROPIC_API_KEY` is set. Emergency questions always get "call 112" first. Rate-limited.

**Other**: frontend script moved to `frontend/app.js`; towns moved to `data/places.json`; map legend moved to the bottom-left. Tests 23 -> 43.

**Not changed**: the map still loads Leaflet and map tiles from the internet, and Open-Meteo is needed for automatic rainfall.

# Changes in v6

**Security and accounts**
- Sessions are now stored in the database, so they survive a restart and work with more than one worker. Tokens are stored hashed.
- A user's role is read on every request. Demoting or deleting an account takes effect at once, not after 12 hours.
- Five wrong passwords for one user and address block login for 5 minutes. Self-registration is limited to 10 accounts per address per hour.
- `python manage.py password ...` now also ends that user's open sessions.
- The server warns at start-up while the demo passwords are unchanged.
- Basic security headers added (nosniff, no framing, same-origin referrer).

**Correctness**
- Publishing rainfall rejects a date that is not a real date.
- Confirming or closing an alert that does not exist returns 404 instead of silently succeeding.
- The "typical value" shown beside each terrain factor is now the same typical non-landslide spot that the explanation compares against (before, it was the median of all map cells).
- "Local relief" is described as about 200 m (7 x 7 cells), matching the paper and the code.

**Text**
- Evidence page: states that non-landslide points are random, labels the importance chart as coming from the gradient-boosting experiment, and explains 282 records versus 280 places. About page explains the same.
- README: new section on records versus places and on 300 versus 400 trees.

**Build scripts**
- `experiment_susceptibility.py` no longer depends on `/home/claude`; it reads from and writes to `../raw` (IMD files from `../raw/ds` or `IMD_DIR`).

**Tests**: 15 -> 23 checks.

**Not changed**: the map still loads Leaflet and OpenStreetMap tiles from the internet. The 2 x 26 MB SRTM tiles are still not included, so `build/` cannot be re-run without them.
