# 🏔️ Landslide Sentinel

**Landslide risk and rainfall alert system for Wayanad, Kerala.**

Pick any spot in the study area and Landslide Sentinel tells you **how landslide-prone the ground is** and **how unusual the rain is right now**, then combines the two into one risk level: **Low · Moderate · High · Critical**. It explains the result, lets authorities publish rainfall and send alerts, and lets residents confirm them.

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Flask](https://img.shields.io/badge/Flask-3.x-black)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Random%20Forest-orange)
![Leaflet](https://img.shields.io/badge/Map-Leaflet-green)
![Tests](https://img.shields.io/badge/smoke%20tests-83%20passing-brightgreen)

> ⚠️ **Decision-support tool, not an official warning system.** In an emergency, call **112**.

---

## ✨ Features

| | |
| --- | --- |
| 🗺️ **Click-to-check map** | Click anywhere to get a spot report: place name, coordinates, combined risk, recommended safety action, elevation, slope, terrain susceptibility and the five nearest mapped landslides. |
| 🧠 **Explainable results** | Each report shows the three terrain factors that pushed the score most. |
| 🌧️ **Rainfall status** | 1-, 3-, 7- and 15-day totals compared with the real 2015–2025 Wayanad monsoon history (Normal / Watch / Warning). Fetches fresh readings automatically every 3 hours. |
| ⏪ **Replay history** | Replay any past day (including the wettest 3 days of 2019) and see how the app would have rated it, with honest limits stated. |
| 🚨 **Alerts for my places** | Follow a town and a distance (2–20 km). Authorities send district-wide or place-based alerts; residents confirm *"I have seen this"*. |
| 👥 **Three roles** | Resident (free), Authority (needs admin approval), Admin (approvals, accounts, activity log). |
| 🤖 **Assistant** | Answers questions using only the app's own data. Works offline with built-in rules; optionally uses a Claude model for natural, multilingual replies. |
| 📄 **PDF reports** | Download a spot report or a rainfall report. |
| 📊 **Evidence page** | Model tests, feature importance, rainfall history, alert frequency and limitations, all in the app. |

---

## 🧩 How it works

```
 Ground (where)                    Rain (when)
 Random forest on slope,           1/3/7/15-day rainfall vs. real
 elevation, relief, position,      Wayanad June–Sept percentiles
 curvature, aspect                 Watch ≥ P90 · Warning ≥ P97
          \                              /
           \                            /
            →  3 × 3 risk table  ←
                     │
        Low · Moderate · High · Critical
```

| Ground \ Rain | Normal | Watch | Warning |
| --- | --- | --- | --- |
| **Low** | Low | Low | Moderate |
| **Medium** | Low | Moderate | High |
| **High** | Moderate | High | Critical |

- **Ground model:** a random forest trained on 280 distinct landslide locations and 1,400 random landslide-free points, scored on every 120 m grid cell in the study area.
- **Rain status:** published by an authority, or read automatically from Open-Meteo. The **higher** of the fresh readings is used, so a calm published status can never hide heavy rain.

---

## 📈 How reliable is it?

Honest numbers, reported on purpose:

- **Spatial-block AUC ≈ 0.74** (whole 11 km blocks hidden from the model). Random splits would show about 0.81, but the app reports the lower, more honest figure.
- The **High** class covers **15 %** of the area and holds **42 %** of mapped landslides. Medium + High cover 50 % and hold 80 %.
- Watch/Warning bands are **percentiles of past rain, not proven landslide triggers**. Only one landslide with an exact date falls inside the rainfall record, and it fell on a day rated Normal.
- The inventory is biased toward roads (about 75 % of landslides are road-linked). Rainfall is on a coarse 0.25° grid.

---

## 🚀 Quick start

**Requirements:** Python 3.10+

```bash
git clone https://github.com/connectchandanaybhat-source/landslide-sentinel.git
cd landslide-sentinel
pip install -r requirements.txt
python app.py
```

Wait about 10 seconds for `Ready.`, then open **http://127.0.0.1:8000**.

On Windows you can double-click `run.bat`. If port 8000 is busy, run `PORT=8010 python app.py` (Windows: `set PORT=8010` first).

Map tiles need an internet connection; everything else works offline.

**Run the self-check** (about 25 seconds):

```bash
python tests/smoke_test.py
```

---

## 🔐 Demo accounts

Demo data is on by default so every page has something to show.

| Username | Password | Role |
| --- | --- | --- |
| `resident` | `user123` | Read and confirm alerts |
| `authority` | `auth123` | Publish rainfall, send and close alerts |
| `admin` | `admin123` | Manage accounts, approvals, activity log |
| `kalpetta_office` | `office123` | Authority request *waiting* for approval |

> **These are demo-only passwords. Change them before any real use:** `python manage.py password admin NewPassword`. The server prints a warning at start-up while a demo password is unchanged.

---

## ⚙️ Configuration

| Variable | Effect |
| --- | --- |
| `SENTINEL_DEMO=0` | Turn demo data off |
| `SENTINEL_AUTO_RAIN=0` | Turn automatic rainfall fetching off |
| `SENTINEL_RAIN_MINUTES=180` | How often rainfall is fetched |
| `ANTHROPIC_API_KEY` | Enable the Claude-written assistant (key stays on the server) |
| `SENTINEL_AI_MODEL` | Choose the model for the assistant |
| `SENTINEL_DB` | Custom path for the SQLite database |

Useful commands: `python manage.py demo`, `demo-clear`, `add <user> <pass> <role>`, `password <user> <new>`.

---

## 🗂️ Project structure

```
landslide-sentinel/
├── app.py              Flask server and API routes
├── manage.py           Account and demo-data commands
├── backend/
│   ├── geo.py          Terrain model, risk table, explanations
│   ├── rain.py         Rainfall percentiles, history replay
│   ├── store.py        Accounts, rainfall, alerts (SQLite)
│   ├── notify.py       Who sees which alert
│   ├── places.py       Town list and distances
│   ├── assistant.py    Offline rules or Claude assistant
│   ├── demo.py         Demonstration data
│   └── report.py       PDF reports
├── frontend/           index.html + app.js (Leaflet map)
├── data/               Terrain grid, training table, rainfall, evidence
├── build/              Scripts that rebuild data/ and run the experiment
├── raw/                Small raw files (inventory, rainfall, results)
└── tests/smoke_test.py 83 end-to-end checks
```

---

## 🧪 Demo walkthrough (5 minutes)

1. **Check a place:** choose *Chooralmala* or click the map; read the ground rating, reasons and nearby landslides.
2. **Change the rain:** switch Normal → Watch → Warning and watch the risk level change while the ground stays the same.
3. **Replay history:** *Rainfall* page → *Wettest 3 days of 2019* (rated Warning), then *27 June 2017* (rated Normal, an honest limit).
4. **Publish rainfall:** log in as `authority`, enter totals and publish.
5. **Send an alert:** *Alerts* page → write a message for *Meppadi*; confirm it as `resident`.
6. **Show the evidence:** open the *Evidence* page.

---

## 📚 Data sources

- **Landslides:** Geological Survey of India inventory (Bhusanket) and NASA Global Landslide Catalog
- **Elevation:** SRTM 1 arc-second (NASA/USGS)
- **Rainfall history:** IMD 0.25° gridded daily rainfall
- **Live rainfall:** Open-Meteo (CC BY 4.0, non-commercial use)
- **Map tiles:** © OpenStreetMap contributors

> The 2026 values in `data/rain_2026_demo.csv` are **demonstration data, not measurements**. Replace them with real IMD values (`date,mm`) to use real 2026 rainfall.

---

## 🛠️ Tech stack

Python · Flask · scikit-learn · NumPy · pandas · SciPy · ReportLab · SQLite · Leaflet · vanilla JavaScript

---

## 👩‍💻 Credits

- **This repository:** maintained and modified by **Chandana Y Bhat**, MCA, Presidency University, Bangalore ([@connectchandanaybhat-source](https://github.com/connectchandanaybhat-source))



## 📜 Licence

No licence file is included yet. Add one (for example MIT) if you want others to reuse the code.
