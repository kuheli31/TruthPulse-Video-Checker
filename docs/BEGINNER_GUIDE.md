# Beginner Guide

Set up TruthPulse Video on an ordinary laptop, with no GPU and no paid services.

## What the app does

You give it a short video. It writes down what is said and shown, picks out the factual claims, looks for dated sources on the web, and tells you which moments are true, false or old news. You can then ask questions, and the answers link to the sources and to the exact second in the video.

## Glossary

| Term | Meaning |
|---|---|
| ASR | Automatic speech recognition: turning speech into text |
| OCR | Optical character recognition: reading text that appears in the picture |
| Claim | One statement that can be checked, such as "the bridge is closed" |
| RAG | Retrieval-augmented generation: the AI may only answer from documents that were looked up first |
| Dual query | Searching twice, once in English and once in the original language |
| Embedding | A list of 768 numbers that represents the meaning of a text |
| `pgvector` | A PostgreSQL extension that stores embeddings and finds similar ones |
| Temporal check | Comparing when an event happened with how the video presents it |
| Stance | Whether a source supports or contradicts a claim |
| Abstention | Saying "not enough evidence" instead of guessing |

## What you need

| Item | Cost | Where |
|---|---|---|
| Python 3.11 or newer | Free | [python.org](https://www.python.org/downloads/) |
| Node.js 20.19 or newer | Free | [nodejs.org](https://nodejs.org/) |
| Gemini API key | Free tier | [Google AI Studio](https://aistudio.google.com/apikey) |
| Neon PostgreSQL | Free tier, optional for local use | [neon.com](https://neon.com/) |

## Setup

Run commands from the project folder unless a step says otherwise.

### 1. Get the code

```bash
git clone <your-repository-url> truthpulse-video
cd truthpulse-video
```

### 2. Install the backend

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 3. Add your Gemini key

The last command above created `.env`, the file that holds your private settings. If you already have one, keep it. Git ignores this file, so it is never uploaded.

Create a key in [Google AI Studio](https://aistudio.google.com/apikey) and put it in `.env`, without quotes or spaces:

```env
GEMINI_API_KEY=your-key
```

On the free tier, Google may use what you send to improve its products. Do not upload private videos.

### 4. Choose a database

| Option | What to do |
|---|---|
| SQLite (default) | Nothing. A file is created at `data/app.db`. |
| Neon PostgreSQL | Create a project in Neon, copy its connection string, and set it as `DATABASE_URL` in `.env`. |

You can paste Neon's string as it is. The app switches it to the right driver and the first migration enables `pgvector`.

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
```

Create the tables:

```bash
alembic upgrade head
```

The backend also runs this at every start, so a forgotten step repairs itself.

### 5. Start the backend

```bash
uvicorn backend.main:app --reload --port 8000
```

Open <http://localhost:8000/api/health>. You should see `"status":"ok"` and `"gemini_configured":true`.

Optional: confirm that every RAG stage works with your key.

```bash
python scripts/check_rag.py
```

### 6. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173> and choose **Get Started**.

### 7. Try it

1. Upload a short clip (up to 25 MB and 120 seconds) or paste a YouTube Shorts link.
2. Watch the five steps finish. This usually takes a minute or more, because the free Gemini tier allows only a few requests per minute.
3. Select a colored marker on the timeline. The video jumps to that claim.
4. Ask "Which timestamp is misleading?" in the chat.

To stop the app, press `Ctrl+C` in both terminals. Next time, activate the virtual environment and repeat steps 5 and 6.

To put it online, follow [Free Deployment Steps](../README.md#free-deployment-steps), then [test the live website](TESTING_GUIDE.md#test-the-live-website).

## All settings

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `development` | A label for the environment |
| `ALLOWED_ORIGINS` | `http://localhost:5173` | Frontend addresses that may call the API, separated by commas |
| `MAX_UPLOAD_MB` | `25` | Largest upload |
| `MAX_VIDEO_SECONDS` | `120` | Longest upload. Longer YouTube videos are checked up to this point. |
| `MAX_CLAIMS_PER_VIDEO` | `8` | Most claims checked per video |
| `RATE_LIMIT_PER_MIN` | `20` | Analyses and chat questions per visitor per minute |
| `TRUST_PROXY_HEADERS` | `false` | Read the visitor's address from proxy headers. Set `true` on Render. |
| `JOB_TIMEOUT_SECONDS` | `300` | A job without progress for this long is marked as failed |
| `EXTRACTION_MODE` | `cloud_light` | `cloud_light` or `worker_queue` |
| `WORKER_API_KEY` | placeholder | Secret shared with the Colab worker. The placeholder is always rejected. |
| `WORKER_TIMEOUT_SECONDS` | `1800` | Time limit for GPU extraction |
| `DATABASE_URL` | SQLite file | SQLite or PostgreSQL address |
| `VECTOR_BACKEND` | `auto` | `auto`, `pgvector` or `python` |
| `GEMINI_API_KEY` | empty | Required to analyse videos and chat |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Verdicts. Can take 30 to 60 seconds per request on the free tier. |
| `GEMINI_FAST_MODEL` | `gemini-3.5-flash-lite` | Transcription, translation, claim extraction and chat |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Embeddings |
| `GEMINI_EMBEDDING_DIM` | `768` | Fixed by the database column |
| `GEMINI_MAX_RPM` | `5` | Requests per minute for each model |
| `RECENT_WINDOW_DAYS` | `30` | How long an event counts as current |
| `TAVILY_API_KEY`, `GNEWS_API_KEY` | empty | Optional extra search services |

The frontend has one setting, `VITE_API_BASE_URL`. It is public, so never put a key there.

## Change the landing animation

Replace `frontend/public/hero-loop.gif` with your own file of the same name. If the file is missing, or the visitor's device asks for reduced motion, a built-in scene is shown instead. Keep the GIF under about 5 MB so the page opens quickly.

## Troubleshooting

| What you see | Likely cause | What to do |
|---|---|---|
| "The server has no Gemini API key yet" | `.env` is missing the key | Add `GEMINI_API_KEY` and restart the backend |
| "The free Gemini quota is used up for now" | The per-minute or daily limit was reached | Wait a minute. If it continues, wait until the daily limit resets. |
| "The server cannot be reached" | The backend is not running, or `ALLOWED_ORIGINS` lacks your frontend address | Start the backend and check the address, without a slash at the end |
| "Waking up free backend server" | Render put the server to sleep | Wait 30 to 60 seconds |
| "This platform does not allow direct access" | TikTok, Instagram and similar sites block downloads | Save the clip and upload the file |
| Log says `gnews rejected its API key` | The key is from another service, such as NewsData.io | Use a key from gnews.io, or leave `GNEWS_API_KEY` empty |
| Many claims are unverified | Search found little, or only social posts | Add a `TAVILY_API_KEY` or `GNEWS_API_KEY` |
| "Processing stopped before it finished" | The server restarted during the job | Submit the video again |
| `Activate.ps1 cannot be loaded` | Windows blocks scripts | Run `Set-ExecutionPolicy -Scope Process RemoteSigned`, then activate again |
| The video area asks for the original file | Uploads are deleted from the server after checking | Choose the file again. It stays on your device. |

Next: [how it works](HIGH_LEVEL_ARCHITECTURE.md), [database](DATABASE_SCHEMA.md), [API](API_DOCS.md), [testing](TESTING_GUIDE.md).
