# Product Requirements Document
## Instagram Reel → YouTube Shorts Automation Worker

**Version:** 1.0  
**Status:** Ready for Build  
**Target Platform:** Railway (cloud-hosted, unattended)  
**Primary Language:** Python 3.11+

---

## 1. Product Overview

### 1.1 Purpose

This system is a fully automated, scheduled background worker that drains an Instagram account's reel backlog and republishes each reel as a YouTube Short — with a fingerprint-altered video and an AI-rewritten caption — running unattended on Railway with no human interaction after initial setup.

### 1.2 Core Value Proposition

- No browser automation. No manual posting.
- Runs on Railway's free/hobby tier with negligible storage.
- Uploads consistently (4× per day) to satisfy YouTube's recommendation algorithm.
- Every upload is unique enough to avoid duplicate-content suppression on both platforms.

### 1.3 Success Criteria

| Metric | Target |
|--------|--------|
| Unattended runtime | 30+ days without intervention |
| Upload success rate | ≥ 95% of queue items |
| Duplicate uploads | 0 (enforced by `seen.txt`) |
| Storage consumed | < 200 MB at any moment |
| Scheduler drift | < 5 minutes per cycle |

---

## 2. System Architecture

### 2.1 High-Level Flow

```
[Instagram Account]
        │
        ▼
  collector.py  ──────► queue.txt (pending IDs)
                                │
              ┌─────────────────▼──────────────────┐
              │           main.py (orchestrator)    │
              └─┬──────────────────────────────────┘
                │
        ┌───────▼────────┐
        │  downloader.py │  ◄── yt-dlp
        └───────┬────────┘
                │  video.mp4 + metadata.json
        ┌───────▼────────┐
        │  processor.py  │  ◄── ffmpeg
        └───────┬────────┘
                │  final.mp4
        ┌───────▼────────┐
        │  ai_writer.py  │  ◄── Groq API
        └───────┬────────┘
                │  title + description + tags
        ┌───────▼────────┐
        │   uploader.py  │  ◄── YouTube Data API v3
        └───────┬────────┘
                │
        seen.txt updated, queue.txt pruned, files deleted
```

### 2.2 Data Flow Summary

```
queue.txt  →  [one reel ID popped]  →  download  →  transform
           →  AI rewrite  →  YouTube upload  →  seen.txt persisted
```

---

## 3. File Structure

```
project/
│
├── main.py            # Orchestrator — runs the full pipeline
├── collector.py       # Scans Instagram, builds/updates queue
├── downloader.py      # Downloads one reel via yt-dlp
├── processor.py       # Transforms video via ffmpeg
├── ai_writer.py       # Rewrites caption via Groq API
├── uploader.py        # Uploads to YouTube via OAuth
│
├── queue.txt          # Pending reel IDs (one per line)
├── seen.txt           # Processed reel IDs (append-only)
│
├── requirements.txt   # Python dependencies
└── railway.json       # Railway cron schedule config
```

> **Storage rule:** `video.mp4`, `final.mp4`, and `metadata.json` are temporary. They must be deleted after each successful upload cycle. Only `queue.txt` and `seen.txt` persist between runs.

---

## 4. Module Specifications

### 4.1 `main.py` — Pipeline Orchestrator

**Responsibility:** Execute the upload pipeline in strict sequence. Handle errors gracefully and log all steps.

**Runtime trigger:** Railway cron — every 6 hours.

**Execution sequence:**

```
1. Read queue.txt
2. If empty → log "Queue empty, exiting" → exit 0
3. Pop the first reel ID from queue.txt
4. Call downloader.run(reel_id) → returns paths to video.mp4 and metadata.json
5. Call processor.run("video.mp4") → returns path to final.mp4
6. Call ai_writer.run("metadata.json") → returns { title, description, tags }
7. Call uploader.run("final.mp4", title, description, tags) → returns youtube_url
8. Append reel_id to seen.txt
9. Remove reel_id from queue.txt
10. Delete video.mp4, final.mp4, metadata.json
11. Log success with youtube_url
```

**Error handling:**

- If any step raises an exception → log the error with traceback → do NOT remove the ID from `queue.txt` → exit with code 1 (Railway will retry on next schedule).
- If upload succeeds but cleanup fails → log warning, continue (non-fatal).

**Environment variables consumed:**

```
GROQ_API_KEY
YOUTUBE_CLIENT_ID
YOUTUBE_CLIENT_SECRET
YOUTUBE_REFRESH_TOKEN
INSTAGRAM_TARGET_URL
```

---

### 4.2 `collector.py` — Queue Builder

**Responsibility:** Scan the target Instagram account, extract all reel IDs, and populate `queue.txt` without adding duplicates already in `seen.txt`.

**Runtime trigger:** Railway cron — once per day (separate schedule from uploader).

**Logic:**

```python
1. Load seen.txt into a set → seen_ids
2. Load queue.txt into a set → queued_ids
3. Use yt-dlp to extract all reel URLs from INSTAGRAM_TARGET_URL
4. Parse reel IDs from each URL
5. new_ids = all_ids - seen_ids - queued_ids
6. Append new_ids to queue.txt (one per line)
7. Log: "Added N new reels. Queue depth: M"
```

**yt-dlp invocation (flat-playlist mode, no download):**

```bash
yt-dlp --flat-playlist --print id <instagram_url>
```

**Deduplication rules:**

- An ID already in `seen.txt` → never added to queue.
- An ID already in `queue.txt` → not added again.
- IDs are Instagram short codes (e.g., `C4ab2xL9Krf`).

**File format — `queue.txt`:**

```
C4ab2xL9Krf
DAbc3yM8Psg
...
```
One ID per line, plain text, UTF-8.

**File format — `seen.txt`:**

Same format. Append-only. Never shrinks.

---

### 4.3 `downloader.py` — Reel Downloader

**Responsibility:** Given a reel ID, download the video file and its metadata to the working directory.

**Function signature:**

```python
def run(reel_id: str) -> dict:
    """
    Returns: {
        "video_path": "video.mp4",
        "metadata_path": "metadata.json"
    }
    Raises: DownloadError on failure
    """
```

**yt-dlp invocation:**

```bash
yt-dlp \
  --output "video.%(ext)s" \
  --write-info-json \
  --no-playlist \
  "https://www.instagram.com/reel/<reel_id>/"
```

**Metadata extracted from info JSON and written to `metadata.json`:**

```json
{
  "reel_id": "C4ab2xL9Krf",
  "original_caption": "...",
  "hashtags": ["#tag1", "#tag2"],
  "duration_seconds": 28,
  "source_url": "https://www.instagram.com/reel/C4ab2xL9Krf/"
}
```

**Constraints:**

- Output video must be named exactly `video.mp4` regardless of source format.
- If yt-dlp downloads a non-mp4 container, convert with ffmpeg post-download.
- Timeout: 120 seconds maximum.

---

### 4.4 `processor.py` — Video Fingerprint Transformer

**Responsibility:** Use ffmpeg to re-encode the video in a way that changes its digital fingerprint while preserving visual quality and vertical (9:16) format.

**Function signature:**

```python
def run(input_path: str) -> str:
    """
    Returns: path to "final.mp4"
    Raises: ProcessingError on failure
    """
```

**ffmpeg transformation requirements:**

| Transform | Purpose |
|-----------|---------|
| Re-encode with H.264 | Changes codec fingerprint |
| Slight color level adjustment (`eq` filter) | Changes pixel hash |
| Scale/pad to 1080×1920 (9:16) | Ensures YouTube Shorts format |
| Normalize audio with `loudnorm` filter | Consistent audio level |
| Add 1-frame offset to presentation timestamp | Alters timing fingerprint |

**ffmpeg command:**

```bash
ffmpeg -i video.mp4 \
  -vf "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,eq=brightness=0.01:saturation=1.01" \
  -c:v libx264 -preset fast -crf 23 \
  -c:a aac -b:a 128k \
  -af loudnorm \
  -movflags +faststart \
  final.mp4
```

**Constraints:**

- Output must be `final.mp4`.
- If input has no audio stream, skip `-c:a` and `-af` flags.
- Maximum processing time: 5 minutes.

---

### 4.5 `ai_writer.py` — Caption Rewriter

**Responsibility:** Send the original Instagram caption to Groq's API and receive a YouTube-optimized title, description, and hashtag set.

**Function signature:**

```python
def run(metadata_path: str) -> dict:
    """
    Returns: {
        "title": str,          # max 100 chars, hook-style
        "description": str,    # 200–500 chars
        "tags": list[str]      # 5–15 tags, no # prefix
    }
    Raises: AIWriterError on failure
    """
```

**Groq API configuration:**

```python
model = "llama3-70b-8192"   # or "mixtral-8x7b-32768"
temperature = 0.8
max_tokens = 400
```

**Prompt template:**

```
You are a YouTube Shorts content writer. Given the following Instagram reel caption and hashtags, 
rewrite them for YouTube. Make the title a compelling hook (under 100 characters). 
Write a natural description (200-500 characters). Generate 5-15 relevant tags without # symbols.

Original caption:
{original_caption}

Original hashtags:
{hashtags}

Respond ONLY in this JSON format:
{
  "title": "...",
  "description": "...",
  "tags": ["tag1", "tag2", ...]
}
```

**Fallback behavior:**

- If Groq returns malformed JSON → retry once.
- If second attempt fails → use truncated original caption as title, original caption as description, extract hashtags as tags (strip `#`).
- Never block the pipeline due to AI failure.

---

### 4.6 `uploader.py` — YouTube Upload Handler

**Responsibility:** Authenticate with YouTube using a stored OAuth refresh token and upload `final.mp4` as a YouTube Short.

**Function signature:**

```python
def run(video_path: str, title: str, description: str, tags: list[str]) -> str:
    """
    Returns: YouTube video URL (e.g., "https://youtu.be/abc123")
    Raises: UploadError on failure
    """
```

**Authentication flow:**

```
1. Use client_id + client_secret + refresh_token from env vars
2. Call Google OAuth token endpoint to get a short-lived access_token
3. Use access_token with googleapiclient to authenticate
4. Never store new tokens to disk (Railway filesystem is ephemeral)
```

**Upload parameters:**

```python
body = {
    "snippet": {
        "title": title,
        "description": description,
        "tags": tags,
        "categoryId": "22",   # People & Blogs — adjust if needed
    },
    "status": {
        "privacyStatus": "public",
        "selfDeclaredMadeForKids": False,
    }
}
```

**Shorts enforcement:**  
YouTube auto-classifies vertical videos under 60 seconds as Shorts. No special parameter is needed. Ensure the processed video is ≤ 60 seconds and 9:16 aspect ratio (handled by `processor.py`).

**Retry policy:**

- On HTTP 5xx → retry up to 3 times with 30-second backoff.
- On HTTP 403 (quota exceeded) → log and raise `UploadError("quota_exceeded")` — `main.py` should NOT mark the ID as seen.
- On HTTP 400 (bad request) → log and raise immediately — do not retry.

---

## 5. Persistent State Files

### 5.1 `queue.txt`

- **Purpose:** Ordered list of reel IDs waiting to be processed.
- **Operations:** Read top line (pop), append new IDs (collector), remove processed IDs.
- **Locking:** Single-process access only. Railway does not run concurrent workers for cron jobs.
- **Empty state:** File exists but is empty (0 bytes). Do not delete the file.

### 5.2 `seen.txt`

- **Purpose:** Permanent record of every reel ID ever processed. Prevents re-upload.
- **Operations:** Append-only. Never delete lines.
- **Initialization:** On first collector run, all discovered IDs are written to both `queue.txt` AND `seen.txt` simultaneously.

---

## 6. Scheduling Configuration

### 6.1 `railway.json`

Railway uses `nixpacks` for builds and supports cron syntax via `railway.json`.

```json
{
  "$schema": "https://railway.app/railway.schema.json",
  "build": {
    "builder": "NIXPACKS"
  },
  "deploy": {
    "startCommand": "python main.py",
    "cronSchedule": "0 */6 * * *"
  }
}
```

> **Note:** Railway only supports a single cron schedule per service. Run `collector.py` as a **separate Railway service** with its own `railway.json` and `cronSchedule: "0 8 * * *"` (daily at 8 AM UTC).

### 6.2 Schedule Summary

| Service | Script | Cron | Frequency |
|---------|--------|------|-----------|
| Uploader | `main.py` | `0 */6 * * *` | Every 6 hours (4×/day) |
| Collector | `collector.py` | `0 8 * * *` | Once daily at 08:00 UTC |

---

## 7. Dependencies

### 7.1 `requirements.txt`

```
yt-dlp>=2024.1.0
google-api-python-client>=2.100.0
google-auth>=2.22.0
google-auth-oauthlib>=1.0.0
groq>=0.4.0
requests>=2.31.0
```

### 7.2 System Dependencies (auto-installed via Nixpacks on Railway)

```
ffmpeg
python3.11
```

Add to `nixpacks.toml` if Nixpacks does not detect ffmpeg automatically:

```toml
[phases.setup]
nixPkgs = ["ffmpeg", "python311"]
```

---

## 8. Environment Variables

All secrets are set in Railway's environment variable dashboard. Never hardcode or commit to source control.

| Variable | Description | Example |
|----------|-------------|---------|
| `INSTAGRAM_TARGET_URL` | Full URL of Instagram profile or reels page | `https://www.instagram.com/username/reels/` |
| `YOUTUBE_CLIENT_ID` | Google OAuth Client ID | `123456.apps.googleusercontent.com` |
| `YOUTUBE_CLIENT_SECRET` | Google OAuth Client Secret | `GOCSPX-...` |
| `YOUTUBE_REFRESH_TOKEN` | Long-lived refresh token from OAuth flow | `1//0g...` |
| `GROQ_API_KEY` | Groq API key | `gsk_...` |

---

## 9. One-Time Setup Procedures

### 9.1 Google OAuth Refresh Token (run locally once)

The refresh token grants permanent upload access without a browser re-login. Obtain it once using this procedure:

```python
# run_oauth.py — execute this locally, not on Railway
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

flow = InstalledAppFlow.from_client_secrets_file("client_secrets.json", SCOPES)
creds = flow.run_local_server(port=8080)

print("REFRESH TOKEN:", creds.refresh_token)
```

Steps:
1. Download `client_secrets.json` from Google Cloud Console (OAuth 2.0 Client → Download JSON).
2. Run `python run_oauth.py` locally.
3. Complete browser consent screen.
4. Copy the printed refresh token into Railway env vars as `YOUTUBE_REFRESH_TOKEN`.
5. Delete `client_secrets.json` and `run_oauth.py` — do not commit these.

### 9.2 Initial Queue Population (run once, locally or on Railway)

```bash
python collector.py
```

This will:
1. Scrape all reel IDs from `INSTAGRAM_TARGET_URL`.
2. Write all IDs to `queue.txt`.
3. Write all IDs to `seen.txt`.
4. Log total count.

After this, deploy to Railway. The first scheduled run of `main.py` will begin processing.

---

## 10. Logging Requirements

All modules must emit structured log lines to stdout. Railway captures stdout automatically.

**Log format:**

```
[TIMESTAMP] [MODULE] [LEVEL] message
```

**Required log events:**

| Event | Level | Module |
|-------|-------|--------|
| Pipeline start with reel ID | INFO | main |
| Queue empty, exiting | INFO | main |
| Download started | INFO | downloader |
| Download complete, file size | INFO | downloader |
| ffmpeg processing started | INFO | processor |
| ffmpeg processing complete, duration | INFO | processor |
| Groq API request sent | INFO | ai_writer |
| Groq response received, title preview | INFO | ai_writer |
| AI fallback triggered | WARN | ai_writer |
| Upload started | INFO | uploader |
| Upload complete with URL | INFO | uploader |
| Quota exceeded | ERROR | uploader |
| Any exception with traceback | ERROR | main |
| Collector: N new reels found | INFO | collector |
| Files cleaned up | INFO | main |

---

## 11. Error Handling Matrix

| Failure Scenario | Action | Retry? | ID Removed from Queue? |
|-----------------|--------|--------|------------------------|
| yt-dlp download fails | Log + exit 1 | Next schedule | No |
| ffmpeg processing fails | Log + exit 1 | Next schedule | No |
| Groq API fails twice | Use fallback content | N/A | Continues pipeline |
| YouTube quota exceeded | Log + exit 1 | Next schedule | No |
| YouTube 400 bad request | Log + exit 1 | No | No |
| YouTube 500 server error | Retry 3× with backoff | Yes (3×) | Only on success |
| Upload succeeds, cleanup fails | Log warning | No | Yes |
| Queue empty | Log info + exit 0 | Next schedule | N/A |

---

## 12. Storage Lifecycle

```
Cycle start:
  working dir contains only queue.txt, seen.txt

After download:
  + video.mp4 (~15–80 MB)
  + metadata.json (~2 KB)

After processing:
  + final.mp4 (~10–60 MB)
  video.mp4 still present

After upload success:
  - video.mp4  DELETED
  - final.mp4  DELETED
  - metadata.json  DELETED

Cycle end:
  working dir contains only queue.txt, seen.txt (updated)
```

**Maximum transient storage:** ~200 MB (two video files simultaneously during processing).

---

## 13. Out of Scope

The following are explicitly NOT part of this system:

- Posting to Instagram (read-only access to source account).
- Downloading full-length videos (Shorts only, ≤ 60 seconds).
- Multiple simultaneous uploads per cycle.
- Analytics reporting or dashboard.
- Notifications (email, Slack, etc.).
- Docker containers or local server setup.
- Any browser automation (Selenium, Playwright, etc.).
- YouTube Ads management or monetization configuration.

---

## 14. Acceptance Criteria (Definition of Done)

A build is considered complete when all of the following are true:

- [ ] `collector.py` successfully populates `queue.txt` and `seen.txt` from a live Instagram account.
- [ ] `main.py` completes a full end-to-end cycle (download → process → rewrite → upload → cleanup) without manual intervention.
- [ ] Uploaded video appears in YouTube Studio as a Short (vertical, ≤ 60s).
- [ ] Re-running the pipeline with the same reel ID does not create a duplicate upload (seen.txt guard works).
- [ ] After 3 cycles, `queue.txt` shrinks by 3 IDs and `seen.txt` grows by 3 IDs.
- [ ] Railway cron fires on schedule (confirmed in Railway deploy logs).
- [ ] No video files remain on disk after a successful cycle.
- [ ] All five environment variables are consumed from env (zero hardcoded secrets).
- [ ] A failed download does not remove the ID from `queue.txt` (confirmed by re-running).

---

*End of PRD — v1.0*
