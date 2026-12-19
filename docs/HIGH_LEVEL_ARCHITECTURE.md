# High-Level Architecture

## System diagram

```mermaid
flowchart TB
    subgraph Vercel["Vercel Free"]
        UI["React + Vite frontend<br/>landing, workspace, chat"]
    end
    subgraph Render["Render Free or any Docker host"]
        API["FastAPI<br/>rate limit, SSRF guard, size cap"]
        PIPE["Pipeline<br/>one job at a time"]
        API --> PIPE
    end
    subgraph Google["Gemini API free tier"]
        GEM["Transcription, translation,<br/>claims, verdicts, chat"]
        EMB["gemini-embedding-001<br/>768 dimensions"]
    end
    subgraph Search["Evidence search"]
        KEYLESS["Web search (ddgs), Bluesky, Reddit"]
        KEYED["Tavily, GNews (optional)"]
    end
    DB[("Neon PostgreSQL + pgvector<br/>or local SQLite")]
    COLAB["Optional Colab T4 worker<br/>TransNetV2, faster-whisper, PaddleOCR"]

    UI -- "REST and status polling" --> API
    PIPE --> GEM
    PIPE --> EMB
    PIPE --> KEYLESS
    PIPE --> KEYED
    API --> DB
    PIPE --> DB
    COLAB -- "X-Worker-Key" --> API
```

Text version:

```text
Browser (Vercel) --REST--> FastAPI (Render) --> Pipeline --> Gemini API
                              |                    |-------> Web search, Bluesky, Reddit, Tavily, GNews
                              v                    v
                        Neon PostgreSQL + pgvector (or SQLite)
                              ^
                              |  X-Worker-Key (optional)
                        Colab T4 GPU worker
```

## What happens to one video

| # | Status | Input | Process | Output | File |
|---|---|---|---|---|---|
| 1 | `queued` | File or URL | Check type, real content, size, duration and address | Row in `videos` | [videos.py](../backend/routers/videos.py), [security.py](../backend/security.py) |
| 2 | `extracting` | Video | YouTube captions, else Gemini video understanding | Rows in `video_shots`; temp file deleted | [extraction.py](../backend/services/extraction.py) |
| 3 | `translating` | Non-English text | Cache lookup, then one batched Gemini call | English text, `translation_cache` | [gemini_client.py](../backend/services/gemini_client.py) |
| 4 | `retrieving` | Transcript | Extract claims and a search query in each language | Claim drafts | [rag_engine.py](../backend/services/rag_engine.py) |
| 5 | `retrieving` | Claim queries | Search all connectors, split, embed, rank | Up to 6 passages per claim | [search_connectors.py](../backend/services/search_connectors.py), [vector_store.py](../backend/services/vector_store.py) |
| 6 | `verifying` | Claims and passages | Gemini judges support; Python applies the date rules | Verdict, confidence, stances | [rag_engine.py](../backend/services/rag_engine.py) |
| 7 | `completed` | Everything above | Saved in one transaction | Result for the dashboard | [pipeline.py](../backend/services/pipeline.py) |

## How a verdict is decided

Gemini answers only one question: do these passages support, refute or distort the claim, and when did the event happen? Ordinary Python code then picks the verdict. The rules are in `decide_verdict` and are covered by tests.

```mermaid
flowchart TD
    A{"Does a source other than<br/>social media back the judgement?"} -- No --> U["UNVERIFIED"]
    A -- Yes --> B{"Judgement"}
    B -- Refuted --> F["FALSE"]
    B -- Distorted --> M["MISLEADING/OUTDATED"]
    B -- Supported --> C{"Timeless fact?"}
    C -- Yes --> T["TRUE-CURRENT"]
    C -- No --> D{"Event within the last 30 days?"}
    D -- Yes --> T
    D -- No --> E{"Presented as current?"}
    E -- Yes --> M
    E -- No --> H["TRUE-HISTORICAL"]
```

| Detail | Rule |
|---|---|
| Three separate dates | Event date, source publication date and today's date are never mixed |
| Conflicting dates | A date from the evidence outranks a date stated in the video |
| Vague dates | "2023-07" counts as the last day of that month, so events are not called old too early |
| No event date | If the newest supporting source is over 180 days old and the video presents the claim as current, the result is `MISLEADING/OUTDATED` with at most 60% confidence |
| Confidence | Capped by source trust and by how many different sites agree. Disputed claims are capped at 60%. |
| Trust scores | Rough starting values by site type. They affect ranking and confidence but never prove a claim. |

## How the chatbot stays grounded

| Step | Safeguard |
|---|---|
| Before | Transcripts, web text and the question are wrapped in tags marked as untrusted data |
| During | Gemini is told to use only the supplied material and to cite every fact |
| After | Links that were not retrieved, unknown `[S#]` labels and times outside the video are removed |
| Finally | An answer left without any valid citation is withheld and shown as "Not enough evidence" |

This checks that citations are real. It cannot prove that each sentence reads its source correctly, so open the source for anything important.

## The two extraction modes

| | `cloud_light` (default) | `worker_queue` (optional) |
|---|---|---|
| Runs on | Backend and Gemini API | Google Colab T4 |
| Shots | Segments of about 5 to 10 seconds | TransNetV2 cuts |
| Speech | YouTube captions or Gemini | faster-whisper |
| On-screen text | Gemini | PaddleOCR |
| Keyframes | No | Yes |
| Good for | Everyday use and demos | Thesis experiments with a fixed, repeatable extractor |

Both modes produce the same rows, so later steps are identical.

## Design choices

| Choice | Benefit | Cost |
|---|---|---|
| No ML library on the server | Idles at about 90 MB, far below Render's 512 MB | Depends on the Gemini API |
| Gemini Files API for uploads | The video streams from disk and never sits in RAM | One extra upload step |
| One job at a time | Predictable memory and quota use | Jobs wait in line |
| Background tasks in the same process | No paid queue service | A restart stops a running job; it is then marked as failed |
| Several claims per verdict call | Fewer requests against the free limit | Longer prompts |
| Date rules in Python | Repeatable and testable | Fixed thresholds |
| Search snippets, not full pages | Fast, light, and no untrusted page downloads | Less context for each source |
| SQLite fallback | Works with no setup | Similarity search is slower on large data |

Related: [database schema](DATABASE_SCHEMA.md), [API](API_DOCS.md), [README](../README.md).
