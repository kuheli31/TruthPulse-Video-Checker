# Database Schema

The same nine tables run on Neon PostgreSQL in production and on SQLite locally. They are defined in [models.py](../backend/models.py) and created by [the first migration](../alembic/versions/0001_initial_schema.py).

## Relationships

```mermaid
erDiagram
    videos ||--o{ video_shots : contains
    videos ||--o{ claims : makes
    video_shots |o--o{ claims : locates
    claims |o--o{ evidence_chunks : is_checked_by
    evidence_sources ||--o{ evidence_chunks : provides
    videos |o--o{ chat_sessions : is_discussed_in
    chat_sessions ||--o{ chat_messages : holds
    videos {
        uuid id PK
        varchar event_id
        varchar status
    }
    video_shots {
        uuid id PK
        uuid video_id FK
    }
    claims {
        uuid id PK
        uuid video_id FK
        uuid shot_id FK
        varchar verdict
    }
    translation_cache {
        char text_hash PK
    }
    evidence_sources {
        uuid id PK
        text url UK
        date published_date
    }
    evidence_chunks {
        uuid id PK
        uuid source_id FK
        uuid claim_id FK
        vector embedding
        varchar stance
    }
    chat_sessions {
        uuid id PK
        uuid video_id FK
    }
    chat_messages {
        uuid id PK
        uuid session_id FK
        varchar role
    }
    api_usage_logs {
        uuid id PK
    }
```

## Tables at a glance

| # | Table | Holds | When the parent is deleted |
|---|---|---|---|
| 1 | [`videos`](#videos) | One submitted video and its job state | No parent |
| 2 | [`video_shots`](#video_shots) | Timestamped speech and on-screen text | Deleted with the video |
| 3 | [`claims`](#claims) | Checkable statements and their verdicts | Deleted with the video |
| 4 | [`translation_cache`](#translation_cache) | Earlier translations | No parent |
| 5 | [`evidence_sources`](#evidence_sources) | Web pages and posts that were found | No parent |
| 6 | [`evidence_chunks`](#evidence_chunks) | Passages compared with a claim | Deleted with its source. `claim_id` is cleared if only the claim goes. |
| 7 | [`chat_sessions`](#chat_sessions) | One conversation | `video_id` is cleared |
| 8 | [`chat_messages`](#chat_messages) | Questions and answers | Deleted with the session |
| 9 | [`api_usage_logs`](#api_usage_logs) | Record of external calls | No parent |

`DELETE /api/videos/{video_id}` goes further than these rules. It also removes the video's passages and chats, and any source that nothing else uses, to save free storage.

## videos

One submitted video and its job state.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `title` | VARCHAR(300) | No |  | File name or video title |
| `source_type` | VARCHAR(10) | No |  | `upload` or `url` |
| `source_url` | TEXT | Yes |  | Link, for URL jobs |
| `duration_sec` | FLOAT | Yes |  | Length in seconds |
| `detected_language` | VARCHAR(35) | Yes |  | ISO 639-1 code. Holds the language hint until extraction finishes. |
| `language_confidence` | FLOAT | Yes |  | 0 to 1 |
| `event_id` | VARCHAR(120) | Yes |  | Groups videos about one event for leakage-free train/test splits |
| `upload_date` | DATE | Yes |  | When the video was posted, if the user gave it |
| `status` | VARCHAR(20) | No |  | `queued`, `extracting`, `translating`, `retrieving`, `verifying`, `completed` or `failed` |
| `progress_pct` | INTEGER | No |  | 0 to 100 |
| `current_stage` | VARCHAR(200) | Yes |  | Text shown under the progress bar |
| `error_message` | TEXT | Yes |  | Reason for a failed job |
| `overall_verdict` | VARCHAR(30) | Yes |  | One of the five verdicts |
| `overall_summary` | TEXT | Yes |  | Short count of results |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |
| `updated_at` | TIMESTAMPTZ | No |  | Last progress; used to find stuck jobs |

## video_shots

Timestamped speech and on-screen text.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `video_id` | UUID | No | FK to `videos`, CASCADE | The video |
| `shot_index` | INTEGER | No |  | Order in the video |
| `start_sec` | FLOAT | No |  | Start |
| `end_sec` | FLOAT | No |  | End |
| `asr_text_original` | TEXT | Yes |  | Speech exactly as spoken |
| `asr_text_english` | TEXT | Yes |  | English version |
| `ocr_text_original` | TEXT | Yes |  | On-screen text exactly as shown |
| `ocr_text_english` | TEXT | Yes |  | English version |
| `detected_lang` | VARCHAR(35) | Yes |  | Language of this shot |
| `keyframe_url` | TEXT | Yes |  | Small preview image (GPU worker only) |
| `combined_claim_flag` | BOOLEAN | No |  | True if a claim here is both spoken and shown |

## claims

Checkable statements and their verdicts.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `video_id` | UUID | No | FK to `videos`, CASCADE | The video |
| `shot_id` | UUID | Yes | FK to `video_shots`, SET NULL | Shot that contains the claim |
| `start_sec` | FLOAT | No |  | Start |
| `end_sec` | FLOAT | No |  | End |
| `modality_source` | VARCHAR(10) | No |  | `ASR`, `OCR`, `VISUAL` or `COMBINED` |
| `claim_text_original` | TEXT | No |  | Words from the video, never altered |
| `claim_text_english` | TEXT | No |  | Self-contained English version |
| `human_corrected_text` | TEXT | Yes |  | Manual correction, for WER/CER and F1 experiments |
| `source_lang` | VARCHAR(35) | Yes |  | Language of the claim |
| `event_date_extracted` | DATE | Yes |  | When the event happened. Partial dates use their first day. |
| `verdict` | VARCHAR(30) | No |  | `TRUE-CURRENT`, `TRUE-HISTORICAL`, `FALSE`, `MISLEADING/OUTDATED` or `UNVERIFIED` |
| `confidence` | FLOAT | No |  | 0.0 to 1.0 |
| `explanation` | TEXT | Yes |  | Reason in plain English |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## translation_cache

Earlier translations.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `text_hash` | CHAR(64) | No | PK | SHA-256 of target language and text |
| `source_lang` | VARCHAR(35) | Yes |  | Detected language |
| `target_lang` | VARCHAR(35) | No |  | Always `en` today |
| `source_text` | TEXT | No |  | Original text |
| `translated_text` | TEXT | No |  | Translation |
| `model_used` | VARCHAR(80) | Yes |  | Configured translation model |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## evidence_sources

Web pages and posts that were found.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `url` | TEXT | No | Unique | Address; each is stored once |
| `canonical_domain` | VARCHAR(255) | No |  | Site name without `www.` |
| `title` | TEXT | Yes |  | Page title |
| `source_type` | VARCHAR(20) | No |  | `ddg`, `tavily`, `gnews`, `reddit` or `bluesky` |
| `language` | VARCHAR(35) | Yes |  | Language, if the source states it |
| `published_date` | DATE | Yes |  | Publication date, if known |
| `fetched_at` | TIMESTAMPTZ | No |  | Last time it was retrieved |
| `content_hash` | CHAR(64) | No |  | SHA-256 of title and text |
| `trust_score` | FLOAT | No |  | Rough starting value by type of site, 0 to 1 |

## evidence_chunks

Passages compared with a claim.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `source_id` | UUID | No | FK to `evidence_sources`, CASCADE | Where the passage comes from |
| `claim_id` | UUID | Yes | FK to `claims`, SET NULL | Claim it was compared with. Empty for general chat searches. |
| `chunk_index` | INTEGER | No |  | Position in the source text |
| `chunk_text` | TEXT | No |  | The passage |
| `language` | VARCHAR(35) | Yes |  | Language, if known |
| `embedding` | `vector(768)` / JSON | Yes |  | 768 numbers. Empty if embeddings were unavailable. |
| `stance` | VARCHAR(20) | No |  | `SUPPORTS`, `CONTRADICTS`, `NEUTRAL` or `UNRELATED` |
| `relevance_score` | FLOAT | No |  | 0 to 1 |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## chat_sessions

One conversation.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `video_id` | UUID | Yes | FK to `videos`, SET NULL | Video it is about. Empty for general questions. |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## chat_messages

Questions and answers.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `session_id` | UUID | No | FK to `chat_sessions`, CASCADE | Conversation |
| `role` | VARCHAR(10) | No |  | `user`, `assistant` or `system` |
| `content` | TEXT | No |  | Message text |
| `citations_json` | JSON | Yes |  | Verified source and timestamp citations |
| `abstained` | BOOLEAN | No |  | True if the evidence was not enough |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## api_usage_logs

Record of external calls.

| Column | Type | Null | Key | Meaning |
|---|---|---|---|---|
| `id` | UUID | No | PK | Identifier |
| `provider` | VARCHAR(30) | No |  | `gemini`, `translation_cache` or a search connector |
| `model` | VARCHAR(80) | Yes |  | Gemini model |
| `operation` | VARCHAR(60) | No |  | For example `translate` or `search` |
| `cache_hit` | BOOLEAN | No |  | True if no API call was needed |
| `status_code` | INTEGER | Yes |  | HTTP status; 0 for a network error |
| `latency_ms` | INTEGER | Yes |  | Duration |
| `created_at` | TIMESTAMPTZ | No |  | When the row was created |

## Vector search

| | PostgreSQL | SQLite |
|---|---|---|
| Storage | `vector(768)` from `pgvector` | JSON list of numbers |
| Similarity | Cosine distance operator `<=>` | Cosine in plain Python |
| Index | HNSW: `ix_evidence_chunks_embedding_hnsw` | None |

An HNSW index links each vector to its near neighbours, so a search visits a small part of the table instead of every row. PostgreSQL's planner decides when the index pays off. Chat searches cover one video, which is usually few enough rows to compare directly.

The final score is 75% vector similarity and 25% keyword overlap. If embeddings are unavailable, keyword overlap is used alone.

## How `translation_cache` saves quota

1. Extra spaces are removed, and the target language and text are hashed with SHA-256.
2. Known hashes are answered from the table without a Gemini request.
3. Only missing texts are sent, up to 40 in one request.

The same slogan in ten videos is therefore translated once. To see the effect:

```sql
SELECT provider, operation, cache_hit, COUNT(*)
FROM api_usage_logs
GROUP BY provider, operation, cache_hit;
```

## Changing the schema

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
alembic check
```

Read the generated file before running it. The HNSW index is written by hand because SQLite has no equivalent.

Related: [architecture](HIGH_LEVEL_ARCHITECTURE.md), [API](API_DOCS.md).
