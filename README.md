# TruthPulse Video

**Fact-check short videos in any language, claim by claim, with dated sources and exact timestamps.**

![React](https://img.shields.io/badge/React-18-149eca) ![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.11-009688) ![Gemini](https://img.shields.io/badge/Gemini-Free_API-4285f4) ![Neon](https://img.shields.io/badge/Neon-pgvector-00b386) ![Vercel](https://img.shields.io/badge/Vercel-Frontend-000000) ![Render](https://img.shields.io/badge/Render-Backend-5a3ff0)

## At a Glance

| | |
|---|---|
| Input | Short video upload, YouTube link, or direct video link |
| Output | Timestamped claims with a verdict, confidence, sources and dates |
| Languages | Detected automatically, including mixed speech such as Hinglish |
| Hardware | No GPU. The backend peaked at 128 MB of RAM with every library loaded. |
| Required key | `GEMINI_API_KEY` (free tier) |
| Cost | Runs on free tiers |
| Accounts | None. Open the page and start. |

## Key Features

| Feature | What it does |
|---|---|
| Claim timeline | Color-coded markers jump to the moment a claim is made |
| Temporal check | Separates the event date, publication date and today, so old footage shared as news is caught |
| Dual-query search | Searches in English and in the original language |
| Grounded chatbot | Cites sources and timestamps, removes invented links, and abstains when evidence is thin |
| Cautious verdicts | Social posts alone never confirm or reject a claim |
| Research export | JSON and CSV with `event_id` and human corrections |
| Light by design | No ML library on the server; translations are cached |
| Optional GPU mode | Free Colab T4 with TransNetV2, faster-whisper and PaddleOCR |

## How the Pipeline Works

```mermaid
flowchart LR
    A["Video"] --> B["Extract<br/>speech and text"] --> C["Translate<br/>to English"] --> D["Find claims"] --> E["Search in<br/>two languages"] --> F["Check evidence<br/>and dates"] --> G["Verdicts<br/>and chat"]
```

| Step | What happens |
|---|---|
| 1. Extract | YouTube captions, or Gemini reads speech and on-screen text with timestamps |
| 2. Translate | Other languages become English. The original words are always kept. |
| 3. Find claims | Gemini lists up to eight statements that can be checked |
| 4. Search | Web, Bluesky and Reddit, plus Tavily and GNews if you add keys |
| 5. Verify | Gemini compares claims with evidence; Python applies the date rules |
| 6. Explore | Timeline, sources, corrections, export and chat |

More detail: [High-Level Architecture](docs/HIGH_LEVEL_ARCHITECTURE.md)

## Tech Stack and Free Deployment Map

| Part | Technology | Free host |
|---|---|---|
| Frontend | React 18, Vite, TypeScript, Tailwind CSS | Vercel |
| Backend | FastAPI, SQLAlchemy, Docker | Render |
| Database | PostgreSQL with `pgvector`; SQLite locally | Neon |
| AI | `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-embedding-001` | Google AI Studio |
| GPU worker (optional) | TransNetV2, faster-whisper, PaddleOCR | Google Colab T4 |

## 5-Class Verdict System

| Verdict | Color | Meaning |
|---|---|---|
| `TRUE-CURRENT` | Emerald | Supported, and recent or timeless |
| `TRUE-HISTORICAL` | Sky blue | Supported, and presented as a past event |
| `FALSE` | Red | Contradicted by sources |
| `MISLEADING/OUTDATED` | Amber | Real facts, but old or missing context |
| `UNVERIFIED` | Slate | Not enough evidence to decide |

## API Endpoints Overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Server state |
| POST | `/api/videos/analyze` | Start a check |
| GET | `/api/videos` | History |
| GET | `/api/videos/{video_id}/status` | Progress |
| GET | `/api/videos/{video_id}/result` | Claims and evidence |
| DELETE | `/api/videos/{video_id}` | Delete a video |
| PATCH | `/api/claims/{claim_id}` | Save a correction |
| POST | `/api/chat` | Ask a question |
| GET | `/api/chat/{session_id}` | Chat history |
| GET | `/api/export/{video_id}` | JSON or CSV |
| POST, GET | `/api/worker/…` | Colab worker, protected by a key |

Examples and error codes: [API Reference](docs/API_DOCS.md)

## Database Tables Overview

| # | Table | Holds |
|---|---|---|
| 1 | `videos` | Submitted videos and job state |
| 2 | `video_shots` | Timestamped speech and on-screen text |
| 3 | `claims` | Claims, verdicts and corrections |
| 4 | `translation_cache` | Earlier translations |
| 5 | `evidence_sources` | Pages and posts that were found |
| 6 | `evidence_chunks` | Passages, embeddings and stances |
| 7 | `chat_sessions` | Conversations |
| 8 | `chat_messages` | Questions, answers and citations |
| 9 | `api_usage_logs` | External calls and cache hits |

Every column: [Database Schema](docs/DATABASE_SCHEMA.md)

## Project Structure

```text
truthpulse-video/
├── alembic/              Database migrations
├── backend/
│   ├── main.py           Application entry point
│   ├── config.py         Settings
│   ├── database.py       Postgres or SQLite
│   ├── models.py         Nine tables
│   ├── schemas.py        API and Gemini output schemas
│   ├── security.py       SSRF guard, upload checks, rate limit
│   ├── routers/          REST endpoints
│   └── services/         Extraction, pipeline, search, RAG, chatbot
├── frontend/
│   ├── public/           hero-loop.gif
│   └── src/              Pages, components, API client
├── worker/               Optional Colab GPU worker
├── scripts/              check_rag.py and check_live.py
├── docs/                 Guides
├── tests/                Automated tests
├── Dockerfile
├── render.yaml
└── requirements.txt
```

## Quick Start

You need Python 3.11+, Node.js 20.19+ and a free [Gemini API key](https://aistudio.google.com/apikey).

1. Install the backend. On Windows, activate with `.venv\Scripts\Activate.ps1` instead.

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.

3. Create the tables.

   ```bash
   alembic upgrade head
   ```

4. Start the backend.

   ```bash
   uvicorn backend.main:app --port 8000
   ```

5. In a second terminal, start the frontend and open <http://localhost:5173>.

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

To confirm that RAG works with your key, run `python scripts/check_rag.py`.

## Documentation Hub

| Guide | Read it to |
|---|---|
| [Beginner Guide](docs/BEGINNER_GUIDE.md) | Set everything up step by step and solve common problems |
| [High-Level Architecture](docs/HIGH_LEVEL_ARCHITECTURE.md) | Understand the pipeline, verdict rules and design choices |
| [Database Schema](docs/DATABASE_SCHEMA.md) | See every table, column and index |
| [API Reference](docs/API_DOCS.md) | Call the backend directly |
| [Testing Guide](docs/TESTING_GUIDE.md) | Run the automated tests, check RAG and test the live website |

## Free Deployment Steps

Push this folder as the root of its own GitHub repository first.

| # | Service | Steps |
|---|---|---|
| 1 | Neon | Create a project and copy its connection string |
| 2 | Render | Choose **New > Blueprint** and select the repository. Enter `DATABASE_URL`, `GEMINI_API_KEY` and `ALLOWED_ORIGINS` (a temporary value is fine). Tables are created at the first start. |
| 3 | Vercel | Import the repository with the root directory `frontend`. Set `VITE_API_BASE_URL` to the Render address and deploy. |
| 4 | Render | Set `ALLOWED_ORIGINS` to the Vercel address, without a slash at the end |
| 5 | Colab (optional) | Set `EXTRACTION_MODE=worker_queue` on Render and open [colab_worker.ipynb](worker/colab_worker.ipynb) with a T4 runtime |

Then check the result with [Test the live website](docs/TESTING_GUIDE.md#test-the-live-website).

## Limitations and Roadmap

| Limitation | Effect | Possible next step |
|---|---|---|
| No accounts | **Anyone with the address can see and delete every video in the history.** Do not use it for private material. | Separate histories by a random key in the browser |
| Gemini free tier | Few requests per minute and per day. Google may use the submitted content to improve its products. | A paid key, or the Colab worker for extraction |
| Render free tier | Sleeps after 15 idle minutes. A restart stops a running job, which is then marked as failed. | Any always-on Docker host |
| Keyless search | Results vary, and Reddit refuses many servers | Add Tavily or GNews keys |
| Search snippets only | The app does not read whole articles | Fetch and split full pages |
| TikTok and Instagram links | Not supported; upload the file | None planned, because these sites block access |
| AI judgement | Verdicts can be wrong. They help a person decide and do not replace checking the sources. | Measure accuracy on a labelled dataset with the export |
