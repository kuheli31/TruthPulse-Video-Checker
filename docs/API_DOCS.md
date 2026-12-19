# API Reference

| Environment | Base URL |
|---|---|
| Local | `http://localhost:8000` |
| Render | `https://<your-service>.onrender.com` |

Interactive documentation is served at `/docs`. No account or token is needed, except for the worker endpoints. The examples use Bash; in PowerShell, write `curl.exe` and keep each command on one line.

## Endpoints

| Method | Path | Purpose | Success |
|---|---|---|---|
| GET | [`/api/health`](#get-apihealth) | Server state | 200 |
| POST | [`/api/videos/analyze`](#post-apivideosanalyze) | Start a check | 202 |
| GET | [`/api/videos`](#get-apivideos) | History | 200 |
| GET | [`/api/videos/{video_id}/status`](#get-apivideosvideo_idstatus) | Progress | 200 |
| GET | [`/api/videos/{video_id}/result`](#get-apivideosvideo_idresult) | Full result | 200 |
| DELETE | [`/api/videos/{video_id}`](#delete-apivideosvideo_id) | Delete a video | 204 |
| PATCH | [`/api/claims/{claim_id}`](#patch-apiclaimsclaim_id) | Save a correction | 200 |
| POST | [`/api/chat`](#post-apichat) | Ask a question | 200 |
| GET | [`/api/chat/{session_id}`](#get-apichatsession_id) | Chat history | 200 |
| GET | [`/api/export/{video_id}`](#get-apiexportvideo_id) | Download data | 200 |
| POST | [`/api/worker/claim-job`](#worker-endpoints) | Take a job | 200 or 204 |
| GET | [`/api/worker/{video_id}/media`](#worker-endpoints) | Download an upload | 200 |
| POST | [`/api/worker/{video_id}/submit-extraction`](#worker-endpoints) | Return shots | 202 |

## GET /api/health

```bash
curl http://localhost:8000/api/health
```

```json
{
  "status": "ok",
  "db_ok": true,
  "db_dialect": "postgresql",
  "vector_backend": "pgvector",
  "extraction_mode": "cloud_light",
  "gemini_configured": true,
  "search_connectors": {"ddg": true, "bluesky": true, "reddit": true, "tavily": false, "gnews": false},
  "max_upload_mb": 25,
  "max_video_seconds": 120
}
```

`search_connectors` shows what is configured, not whether a service is answering right now. `status` is `degraded` if the database cannot be reached.

## POST /api/videos/analyze

Send either a file or a URL. Rate limited.

| Field | Where | Required | Notes |
|---|---|---|---|
| `file` | Form | For uploads | MP4, MOV, WebM, M4V or 3GP |
| `url` | JSON | For URLs | YouTube, or a direct link to a file of one of those types |
| `language_hint` | Both | No | ISO 639-1 code, default `auto` |
| `event_id` | Both | No | Up to 120 characters |
| `upload_date` | Both | No | When the video was posted, `YYYY-MM-DD` |

```bash
curl -X POST http://localhost:8000/api/videos/analyze \
  -F "file=@clip.mp4;type=video/mp4" -F "language_hint=auto" -F "event_id=delhi-flood-2023"
```

```bash
curl -X POST http://localhost:8000/api/videos/analyze \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.youtube.com/shorts/VIDEO_ID", "language_hint": "hi"}'
```

```json
{"video_id": "6d8f7c0f-6a53-446a-bfdc-c40fdcba396b", "status": "queued"}
```

## GET /api/videos

Newest first. Query: `page` (default 1) and `page_size` (default 20, up to 100).

```bash
curl "http://localhost:8000/api/videos?page=1&page_size=20"
```

```json
{"items": [{"id": "6d8f7c0f-…", "title": "flood clip", "status": "completed", "overall_verdict": "FALSE"}], "total": 1, "page": 1, "page_size": 20}
```

Each item has all the fields of `video` in the [result](#get-apivideosvideo_idresult).

## GET /api/videos/{video_id}/status

Ask every two seconds until `status` is `completed` or `failed`.

```bash
curl http://localhost:8000/api/videos/VIDEO_ID/status
```

```json
{
  "video_id": "6d8f7c0f-6a53-446a-bfdc-c40fdcba396b",
  "status": "retrieving",
  "progress_pct": 60,
  "current_stage": "Searching sources for claim 3 of 5",
  "error_message": null
}
```

## GET /api/videos/{video_id}/result

```bash
curl http://localhost:8000/api/videos/VIDEO_ID/result
```

```json
{
  "video": {
    "id": "6d8f7c0f-6a53-446a-bfdc-c40fdcba396b",
    "title": "flood clip",
    "source_type": "upload",
    "source_url": null,
    "duration_sec": 10.0,
    "detected_language": "hi",
    "language_confidence": 0.97,
    "event_id": "delhi-flood-2023",
    "upload_date": null,
    "status": "completed",
    "progress_pct": 100,
    "current_stage": "Done",
    "error_message": null,
    "overall_verdict": "MISLEADING/OUTDATED",
    "overall_summary": "Checked 1 claim: 1 misleading or outdated.",
    "created_at": "2026-12-19T16:40:00Z",
    "updated_at": "2026-12-19T16:41:10Z"
  },
  "shots": [{
    "id": "0b1c…", "shot_index": 0, "start_sec": 0.0, "end_sec": 3.0,
    "asr_text_original": "दिल्ली में आज बाढ़ आई है", "asr_text_english": "Delhi has flooded today",
    "ocr_text_original": "BREAKING NEWS", "ocr_text_english": "BREAKING NEWS",
    "detected_lang": "hi", "keyframe_url": null, "combined_claim_flag": false
  }],
  "claims": [{
    "id": "91aa…", "video_id": "6d8f7c0f-…", "shot_id": "0b1c…",
    "start_sec": 0.0, "end_sec": 3.0, "modality_source": "ASR",
    "claim_text_original": "दिल्ली में आज बाढ़ आई है",
    "claim_text_english": "Severe flooding has hit Delhi today.",
    "human_corrected_text": null, "source_lang": "hi",
    "event_date_extracted": "2023-07-13",
    "verdict": "MISLEADING/OUTDATED", "confidence": 0.84,
    "explanation": "… The event dates from 2023-07-13, but the video presents it as current.",
    "keyframe_url": null,
    "evidence": [{
      "id": "c77e…", "url": "https://www.example.com/delhi-flood", "domain": "example.com",
      "title": "Delhi flooded", "source_type": "ddg", "published_date": "2023-07-13",
      "trust_score": 0.5, "chunk_text": "…", "language": null,
      "stance": "SUPPORTS", "relevance_score": 0.81
    }]
  }]
}
```

`shots` and `claims` are empty until the job completes.

## DELETE /api/videos/{video_id}

Deletes the video with its shots, claims, passages, chats and temporary file. This cannot be undone.

```bash
curl -X DELETE http://localhost:8000/api/videos/VIDEO_ID
```

Returns `204` with no body.

## PATCH /api/claims/{claim_id}

Saves a transcript correction. Send `null` or an empty text to remove it. The verdict does not change.

```bash
curl -X PATCH http://localhost:8000/api/claims/CLAIM_ID \
  -H "Content-Type: application/json" -d '{"human_corrected_text": "दिल्ली में आज भीषण बाढ़ आई है"}'
```

Returns the updated claim, in the same form as in the result.

## POST /api/chat

Rate limited. Leave out `session_id` to start a conversation. With `video_id`, answers use that video and its sources. Without it, the question is searched on the web.

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"video_id": "VIDEO_ID", "question": "Why was this marked outdated?"}'
```

```json
{
  "session_id": "3f0e…",
  "message": {
    "id": "a41b…",
    "role": "assistant",
    "content": "The flood shown at [00:00-00:03] happened in July 2023 [S1].",
    "citations": [
      {"kind": "timestamp", "label": "00:00-00:03", "start_sec": 0.0, "end_sec": 3.0, "url": null, "title": null, "domain": null, "published_date": null},
      {"kind": "source", "label": "S1", "url": "https://www.example.com/delhi-flood", "title": "Delhi flooded", "domain": "example.com", "published_date": "2023-07-13", "start_sec": null, "end_sec": null}
    ],
    "abstained": false,
    "created_at": "2026-12-19T16:45:00Z"
  }
}
```

If the evidence is not enough, `abstained` is `true` and `content` says what is missing. `[S#]` labels belong to one answer, so use that message's `citations` to resolve them.

## GET /api/chat/{session_id}

```bash
curl http://localhost:8000/api/chat/SESSION_ID
```

```json
{"session_id": "3f0e…", "video_id": "6d8f7c0f-…", "messages": []}
```

`messages` holds every message, oldest first, in the form shown above.

## GET /api/export/{video_id}

| `format` | Content |
|---|---|
| `json` (default) | The same record as `/result` |
| `csv` | One row per claim, with `event_id`, both texts, the correction, verdict and source links |

```bash
curl -o dataset.csv "http://localhost:8000/api/export/VIDEO_ID?format=csv"
```

CSV files use UTF-8 with a byte-order mark, so Excel shows every script. A text that starts with `=`, `+`, `-` or `@` gets a leading `'` so that spreadsheets do not run it as a formula. Use JSON if you need the exact text.

## Worker endpoints

Used by the Colab notebook when `EXTRACTION_MODE=worker_queue`. Send the key from `WORKER_API_KEY` in `X-Worker-Key`.

```bash
curl -X POST http://localhost:8000/api/worker/claim-job -H "X-Worker-Key: YOUR_KEY"
```

```json
{
  "video_id": "6d8f7c0f-6a53-446a-bfdc-c40fdcba396b",
  "source_type": "upload",
  "source_url": null,
  "media_path": "/api/worker/6d8f7c0f-6a53-446a-bfdc-c40fdcba396b/media",
  "language_hint": "auto",
  "max_video_seconds": 120
}
```

`204` means that no job is waiting. Download an upload from `media_path`:

```bash
curl -o video.mp4 http://localhost:8000/api/worker/VIDEO_ID/media -H "X-Worker-Key: YOUR_KEY"
```

Return the shots. The server then continues with translation.

```bash
curl -X POST http://localhost:8000/api/worker/VIDEO_ID/submit-extraction \
  -H "X-Worker-Key: YOUR_KEY" -H "Content-Type: application/json" \
  -d '{"detected_language": "hi", "language_confidence": 0.97, "duration_sec": 10, "shots": [{"start_sec": 0, "end_sec": 3, "asr_text": "…", "ocr_text": "…"}]}'
```

```json
{"video_id": "6d8f7c0f-6a53-446a-bfdc-c40fdcba396b", "status": "translating"}
```

To report a failure, send `{"error": "reason"}` instead.

## Errors

Errors are JSON with a `detail` field. It is a sentence, or a list when the framework rejects a field.

```json
{"detail": "Local and private addresses are not allowed."}
```

| Code | Meaning |
|---|---|
| `400` | Unsafe or invalid URL, invalid JSON, or a chat about an unfinished video |
| `401` | Missing or wrong `X-Worker-Key` |
| `404` | Video, claim or chat not found |
| `409` | Worker job is not in the expected state, or the server is not in `worker_queue` mode |
| `413` | Upload is larger than `MAX_UPLOAD_MB` |
| `415` | Body is neither a form nor JSON |
| `422` | Unsupported file or link, video too long, or an invalid field |
| `429` | Too many requests. Wait for the seconds given in `Retry-After`. |
| `500` | Unexpected server error |
| `503` | Gemini has no key, no quota left, or is unavailable |

Related: [architecture](HIGH_LEVEL_ARCHITECTURE.md), [database schema](DATABASE_SCHEMA.md).
