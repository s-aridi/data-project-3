# DS5220 — Data Project 3: CS2 Player Count Tracker

A serverless data pipeline that tracks the number of concurrent players in
**Counter-Strike 2** on Steam, sampled every 5 minutes, exposed through an
API and a Discord slash command.

---

## What I Tracked & Why

CS2's concurrent player count is published by Steam as a single number, updated
continuously. It's a good source for a meaningful time series:

- It changes on a cadence that 5-minute sampling captures cleanly
- A single sample is boring — but a series reveals the daily cycle (morning
  lull, evening peak), the weekend bump, and the spikes from major patches
  or tournaments
- It's free, requires no API key, and has no rate-limit concerns at this cadence

Steam's `GetNumberOfCurrentPlayers` endpoint with CS2's app ID (`730`) returns
the live count.

---

## Architecture
┌─────────────────────┐
│ EventBridge         │
│ rate(5 minutes)     │
└──────────┬──────────┘
│ invokes
▼
┌─────────────────────┐    ┌─────────────────────┐
│ Lambda: cs2_ingest  │───▶│ Steam API           │
│                     │◀───│ player_count        │
│                     │    └─────────────────────┘
│                     │    ┌─────────────────────┐
│                     │───▶│ DynamoDB:           │
│                     │    │ cs2_players         │
│                     │    └─────────────────────┘
│                     │    ┌─────────────────────┐
│                     │───▶│ S3 (public):        │
│                     │    │ cs2-plots-saridi    │
└─────────────────────┘    │ /cs2/latest.svg     │
└─────────────────────┘
┌─────────────────────┐
│ Discord Bot / curl  │
└──────────┬──────────┘
│ HTTPS
▼
┌─────────────────────┐    ┌─────────────────────┐
│ API Gateway         │───▶│ Lambda: cs2-api-dev │
│                     │    │ (Chalice)           │
└─────────────────────┘    │                     │
│ ┌─────────────────┐ │
│ │ GET /current    │ │───▶ DynamoDB read
│ │ GET /trend      │ │───▶ DynamoDB read
│ │ GET /plot       │ │───▶ returns S3 URL
│ │ GET /           │ │
│ └─────────────────┘ │
└─────────────────────┘

## Sampling & Storage

- **Cadence**: every 5 minutes (`rate(5 minutes)` EventBridge schedule)
- **Source**: `https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=730`
- **Datastore**: DynamoDB table `cs2_players`

### Schema

| Field | Type | Role |
|---|---|---|
| `app_id` | String | Partition key — `"730"` for CS2 (lets the table extend to other Steam games later) |
| `timestamp` | Number | Sort key — Unix epoch seconds at write time |
| `player_count` | Number | The concurrent player count from Steam |
| `iso_time` | String | Human-readable UTC timestamp, useful for debugging in the console |

The schema was designed around the queries the API needs:

- `/current` → query `app_id = "730"` with `Limit=1, ScanIndexForward=False` (newest one row)
- `/trend` → query `app_id = "730" AND timestamp BETWEEN day_ago AND now`

Both queries use the partition + sort key directly, so they're efficient and cheap.

---

## API Resources

Base URL: `https://k2dwv0p61b.execute-api.us-east-1.amazonaws.com/api/`

| Resource | Returns |
|---|---|
| `GET /` | Zone apex — `{"about": "...", "resources": [...]}` per the project contract |
| `GET /current` | The most recent sample, formatted: `"620,982 players currently in CS2 (as of 3 minutes ago)."` |
| `GET /trend` | Derived stats over the last 24h: latest, peak, low, average, and sample count |
| `GET /plot` | Stable URL to an SVG line chart of the last 24h, regenerated after each ingest |

All non-root resources return `{"response": <value>}` per the contract.

---

## Plot Rendering: Render-on-Write + Hand-Rolled SVG

Two choices worth flagging:

**Render on write, not on request.** The ingest Lambda regenerates the plot
after each successful sample and uploads it to a fixed S3 key
(`cs2/latest.svg`). The `/plot` API endpoint just returns that stable URL.
This avoids matplotlib cold starts on the API Lambda and keeps reads fast.

**SVG, hand-rolled.** Instead of pulling in matplotlib (a ~70 MB dependency
that needs a Lambda layer), the plot is generated as raw SVG using ~50 lines
of standard-library Python. The result is a crisp, scalable chart with zero
external dependencies, a Catppuccin Mocha color scheme, and instant cold starts.

---

## Logging & Exception Handling

Per the brief's emphasis on logging and exception handling:

- The API Lambda uses `app.log` (Chalice's CloudWatch-piped logger), with
  `info` at every route entry and `error(..., exc_info=True)` in every except
  block.
- The ingest Lambda wraps the Steam fetch, the DynamoDB write, and the plot
  generation each in their own try/except. A plot-generation failure does
  not block the data write — the ingest stays robust even if downstream
  steps misbehave.
- All failures return `statusCode: 200` with a logged "skipped" body, so a
  bad upstream call produces a logged gap, not a cascade of EventBridge retries.

---

## Discord Bot

**Project ID**: `cs2-player-count`

Try it in `#dp3`:
/project cs2-player-count
/project cs2-player-count current
/project cs2-player-count trend
/project cs2-player-count plot

---

## Repository Layout
dp3/
├── README.md                    # this file
├── ingest_lambda/
│   └── lambda_function.py       # Part 1 ingest — Steam → DynamoDB + S3 plot
└── cs2-api/                     # Part 2 Chalice app
├── app.py
├── requirements.txt
└── .chalice/
├── config.json
└── policy-dev.json

---

## Stretch Goals

- **Hand-rolled SVG plotting** with no charting library or Lambda layer —
  reduced deployment footprint, eliminated cold-start hit, and gave full
  control over visual style
- **Render-on-write architecture** — plot stays fresh within 5 minutes
  while keeping the API path matplotlib-free
- **Defensive ingest design** — plot failures are isolated from data writes;
  upstream failures produce logged gaps rather than retry storms

---

## Region & Resources

- **Region**: `us-east-1`
- **DynamoDB table**: `cs2_players`
- **S3 bucket**: `cs2-plots-saridi` (public read on `cs2/*`)
- **Lambda functions**: `cs2_ingest`, `cs2-api-dev`
- **EventBridge schedule**: `cs2_ingest_5min` (rate: 5 minutes)
- **API Gateway**: `cs2-api` (auto-managed by Chalice)
