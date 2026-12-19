# Testing Guide

| I want to | Go to |
|---|---|
| Run the automated tests | [Run everything](#run-everything) |
| Check that RAG works with my own key | [Check RAG with your real key](#check-rag-with-your-real-key) |
| Test the website after deploying it | [Test the live website](#test-the-live-website) |
| Click through every feature | [Manual checklist](#manual-checklist) |

Automated tests replace Gemini and the search services with fakes, so they use no API quota and need no key.

## Run everything

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -v
```

```bash
cd frontend
npm install
npm run build
```

`npm run build` checks the TypeScript types first and stops on any error.

## Test matrix

| File | Covers |
|---|---|
| [test_health.py](../tests/test_health.py) | Health output, no secrets in it, exactly nine tables |
| [test_security_ssrf.py](../tests/test_security_ssrf.py) | Private addresses, redirects, changed DNS answers, bad or oversized uploads, prompt-injection tags |
| [test_rate_limit.py](../tests/test_rate_limit.py) | `429` per visitor, faked proxy headers, sliding window |
| [test_translation_cache.py](../tests/test_translation_cache.py) | Cache hits, partial batches, failed translations not stored |
| [test_rag_temporal.py](../tests/test_rag_temporal.py) | Every verdict rule, partial dates, confidence limits, dual-query search, ranking in several scripts |
| [test_chat_abstention.py](../tests/test_chat_abstention.py) | Invented links and timestamps removed, uncited answers withheld, non-English questions |
| [test_pipeline_api.py](../tests/test_pipeline_api.py) | Full job from upload to verdict, export, delete, stuck jobs, GPU worker handoff |
| [test_gemini_requests.py](../tests/test_gemini_requests.py) | The real Google SDK over a fake network: schemas, retries, fallback model, pacing |
| [test_worker.py](../tests/test_worker.py) | Worker helpers, and that the notebook matches the script |

Not covered: the quality of Gemini's answers, live search results, and the GPU models on Colab. Use the manual checks for those.

## Check RAG with your real key

This runs each RAG stage once with real services. It needs `GEMINI_API_KEY` in `.env` and uses about five free requests.

```bash
python scripts/check_rag.py
```

| Stage | What it proves | Code |
|---|---|---|
| 1. Database | Tables exist and vector storage is ready | [database.py](../backend/database.py) |
| 2. Translation | Gemini accepts your key | [gemini_client.py](../backend/services/gemini_client.py) |
| 3. Dual-query search | Sources are found in two languages | [search_connectors.py](../backend/services/search_connectors.py) |
| 4. Embeddings and ranking | The best passages come first | [vector_store.py](../backend/services/vector_store.py) |
| 5. Verdict | "The Eiffel Tower is in Berlin" is judged `FALSE` | [rag_engine.py](../backend/services/rag_engine.py) |
| 6. Grounded chat | The answer cites a real source | [chatbot.py](../backend/services/chatbot.py) |

The last line should be `RAG works end to end.` A failed stage prints `[FAILED]` with the reason.

## Test the live website

Deploy first by following [Free Deployment Steps](../README.md#free-deployment-steps). You then have two addresses:

| Part | Example |
|---|---|
| Website (Vercel) | `https://your-app.vercel.app` |
| API (Render) | `https://your-api.onrender.com` |

### 1. Quick look in the browser

1. Open `https://your-api.onrender.com/api/health`. The first visit can take a minute while the free server wakes up.
2. Check that it shows `"status":"ok"`, `"db_dialect":"postgresql"` and `"gemini_configured":true`.
3. Open the website and choose **Get Started**. The top bar should say **Server online**.

### 2. Automatic check

Run this on your computer, from the project folder with the virtual environment active. Put in your own addresses.

```bash
python scripts/check_live.py --site https://your-app.vercel.app --api https://your-api.onrender.com
```

It checks the pages, the link between website and API, the database, the key, the address blocking and one RAG question. Every failure comes with a fix.

To run one complete analysis as well, add a short clip. The script deletes its test video afterwards.

```bash
python scripts/check_live.py --site https://your-app.vercel.app --api https://your-api.onrender.com --video clip.mp4
```

### 3. Try it as a visitor

| # | Do this on the website | Expect |
|---|---|---|
| 1 | Open it on a phone and on a computer | The layout fits both |
| 2 | Upload a 10 to 30 second news clip | All five steps finish and claims appear |
| 3 | Select a timeline marker | The video jumps to that moment |
| 4 | Open the sources on a claim card | Real pages open in a new tab |
| 5 | Ask "Which timestamp is misleading?" | The answer has timestamp and source links |
| 6 | Ask something the video does not mention | "Not enough evidence" |
| 7 | Reload the page | The result and the chat are still there |
| 8 | In Render, choose **Manual Deploy > Restart service**, then open the history | The video is still listed, so Neon is storing it |
| 9 | Delete the video | It leaves the history |

### 4. If something fails

| Problem | Cause | Fix |
|---|---|---|
| "The server cannot be reached", but `/api/health` opens | The API does not allow this website | Set `ALLOWED_ORIGINS` on Render to the exact Vercel address, with `https://` and no slash at the end |
| The website calls `localhost:8000` | The API address was missing when the site was built | Set `VITE_API_BASE_URL` in Vercel and **redeploy** |
| `"db_dialect":"sqlite"` | `DATABASE_URL` is not set on Render | Add the Neon connection string |
| `"gemini_configured":false` | The key is missing on Render | Add `GEMINI_API_KEY`. Your local `.env` is never uploaded. |
| Render stops while deploying | Usually a wrong database address | Read the last lines of the Render log |
| Works locally, but YouTube links are slower online | YouTube often refuses captions to cloud servers | Nothing to do. Gemini reads the video instead. |

Vercel preview addresses differ from the main address, so test with the main one or add the preview address to `ALLOWED_ORIGINS`, separated by a comma.

## Run the suite on PostgreSQL

Use an empty, disposable database with `pgvector`. **The tests delete every row in it.**

```bash
docker run --rm -d --name truthpulse-test -e POSTGRES_PASSWORD=test -p 5433:5432 pgvector/pgvector:pg17
```

```bash
TEST_DATABASE_URL=postgresql://postgres:test@localhost:5433/postgres pytest -v
```

In PowerShell, set the variable first with `$env:TEST_DATABASE_URL = "..."`, then run `pytest -v`. Remove it afterwards with `Remove-Item Env:TEST_DATABASE_URL`.

## Manual checklist

| # | Do this | Expect |
|---|---|---|
| 1 | Open `/` | The animation plays behind **Get Started**. No account is asked for. |
| 2 | Choose **Get Started** | The workspace opens with a smooth transition |
| 3 | Rename `hero-loop.gif` and reload | The built-in animation appears, with no broken image |
| 4 | Upload a short clip that is not in English | All five steps run. Cards show the original words and an English translation. |
| 5 | Paste a YouTube Shorts link | The video plays in the page and timestamps move it |
| 6 | Select a timeline marker while the video plays | The video jumps and the matching card is outlined |
| 7 | Check an old news clip that is presented as new | `MISLEADING/OUTDATED`, with the event date in the explanation |
| 8 | Paste `http://169.254.169.254/latest/meta-data` | "Local and private addresses are not allowed." |
| 9 | Send the request below 21 times in a minute | The last answer is `429` |
| 10 | Ask the chat something the video does not mention | "Not enough evidence" |
| 11 | Ask a question in another language | The answer is in that language |
| 12 | Correct a transcript, then export CSV | `human_corrected_text` holds the correction |
| 13 | Delete the video | It disappears from the history |
| 14 | Stop the backend and reload | A waking-up notice appears after three seconds |
| 15 | Turn on reduced motion in the system settings | The landing page stays still |

For check 9, in Bash:

```bash
for i in $(seq 21); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/api/videos/analyze \
    -H "Content-Type: application/json" -d '{"url":"http://localhost/a.mp4"}'
done
```

You should see `400` twenty times, then `429`. Without a Gemini key the first twenty are `503`.

## Check the rows in Neon

Open the SQL editor in Neon:

```sql
SELECT status, overall_verdict, detected_language FROM videos ORDER BY created_at DESC LIMIT 5;
SELECT verdict, COUNT(*) FROM claims GROUP BY verdict;
SELECT COUNT(*) AS with_embedding FROM evidence_chunks WHERE embedding IS NOT NULL;
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
```

Related: [beginner guide](BEGINNER_GUIDE.md), [API](API_DOCS.md).
