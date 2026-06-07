# Wix Portfolio Automation — Implementation Plan

## Context
The client currently spends significant time manually updating an interior design portfolio on Wix: parsing WhatsApp messages, downloading from Drive, filtering/compressing images, and running a brittle AutoHotkey script to fill in upload metadata. This plan builds a deterministic Python pipeline with LLM calls at the three judgment-heavy steps, replacing all of that manual work while keeping a human in the loop at each stage boundary.

---

## Project Structure

```
website-updates/
├── existing/                   # keep as-is (reference only)
├── pipeline/
│   ├── config.py               # env vars, constants, Wix collection IDs
│   ├── stage1_ingest.py        # WhatsApp → structured job list (LLM)
│   ├── stage2_fetch.py         # Google Drive download (code)
│   ├── stage3_filter.py        # dedup + owner/non-interior detection (heuristic + LLM)
│   ├── stage4_process.py       # compress + rename, refactored from existing/main.py
│   ├── stage5_cover.py         # cover image ranking (LLM vision)
│   ├── stage6_upload.py        # Wix Media Manager + Data Collections upload (code)
│   └── hitl.py                 # shared HITL checkpoint helpers (Rich tables + prompts)
├── main.py                     # CLI orchestrator — runs stages in order, pauses at HITL
├── smoke_test_wix.py           # one-off: confirm auth + list collection IDs
├── .env                        # WIX_API_KEY, WIX_SITE_ID, WIX_ACCOUNT_ID, ANTHROPIC_API_KEY
└── requirements.txt
```

---

## Implementation Order (highest leverage first)

### Step 0 — Smoke test Wix API (before anything else)

**File:** `smoke_test_wix.py`

1. List all collections via `POST /wix-data/v2/collections/query`. Print `id` + `displayName` — capture the per-house-type collection IDs.
2. Test upload via Media Manager API to confirm write permissions.
3. Insert one dummy item into a test collection and delete it.

**Why first:** if Wix API access is not enabled on the client's plan, the whole upload stage falls apart. Fail fast.

---

### Step 1 — Scaffold + config

`requirements.txt`: anthropic, google-api-python-client, google-auth-oauthlib, imagehash, Pillow, requests, python-dotenv, rich, questionary

`pipeline/config.py`: load env vars; define `COLLECTION_IDS: dict[str, str]` mapping house-type strings to Wix collection UUIDs (fill in after smoke test). Define `COMPRESS_THRESHOLD_BYTES = 250 * 1024`.

---

### Step 2 — Stage 1: WhatsApp → structured jobs (LLM)

**Input:** raw WhatsApp message text (stdin or .txt file)

**Output:** `list[Job]`:
```python
{
  "type": "new_project" | "team_member" | "blog_post",
  "house_type": str,
  "address": str,
  "drive_link": str | None,
  "notes": str,
}
```

LLM: `claude-sonnet-4-6`, text model, few-shot prompt → JSON array. **HITL:** Rich table → confirm/edit/abort.

---

### Step 3 — Stage 2: Google Drive download (code)

Parse folder ID from share URL. User OAuth via `google-api-python-client`. Download images to `data/<batch>/<house_type> - <address>/`. Skip already-downloaded files (idempotent re-runs).

---

### Step 4 — Stage 3: Filter (heuristic + LLM vision)

1. **Perceptual dedup:** `imagehash.average_hash`, hamming ≤ 8 → flag smaller file.
2. **Owner/non-interior:** Claude vision in batches of ≤ 20, flag people/faces/outdoor-only/utility shots.

**HITL:** Rich table of flagged images + reasons. Never auto-delete — move to `_flagged/` subfolder.

---

### Step 5 — Stage 4: Compress + rename (code, fixes existing/main.py)

Fixes vs. `existing/main.py`:
- **Bug fix:** `25000 * 1024` → `250 * 1024` bytes threshold
- **Iterative compression:** loop reducing quality by 5 per iteration (floor: 40) instead of single-pass quality=90
- **Parameterized:** `process_folder(folder_path, house_type, address)` — no hardcoded paths
- **Multi-format:** `.jpg`, `.jpeg`, `.png`
- **Cover slot:** preserve `start1.*` as `<prefix>-000` so it sorts first

---

### Step 6 — Stage 5: Cover image selection (LLM vision)

Send top 10 images as base64 to Claude vision. Prompt ranks by portfolio hero quality. **HITL:** questionary select menu — user picks cover. Rename to `start1.jpg` **before** Stage 4 rename runs.

---

### Step 7 — Stage 6: Wix upload (code)

Per image:
1. `POST /site-media/v1/files/upload/url` → get upload URL → `PUT` binary → get `wixMediaUrl`
2. `POST /wix-data/v2/items` → insert `{title: house_type, description: address, image: wixMediaUrl}`

Headers: `Authorization: <api_key>` (no Bearer), `wix-site-id: <id>`. **HITL:** summary before touching Wix. 100ms sleep between uploads.

---

### Step 8 — main.py CLI orchestrator

```
python main.py --batch "Q2'26 Updates" --messages messages.txt
```

Stages run in order 1→6, pausing at HITL checkpoints. `--start-from <stage>` resumes from any stage using sidecar JSON files written between stages.

---

## Key Design Decisions

| Decision | Rationale |
|---|---|
| No auto-delete | Move flagged to `_flagged/` — nothing irreversible until trust is built |
| Sidecar JSON between stages | Runs are resumable and auditable |
| LLM called as function, not agent loop | Cheaper, simpler, deterministic |
| CLI-first, no web dashboard | Per-quarter batch workflow doesn't need hosting complexity |
| Cover selection (Stage 5) before rename (Stage 4) | `start1.jpg` label survives sequential rename |

---

## Verification

1. `python smoke_test_wix.py` — lists collections, completes test upload/delete cycle
2. Compression fix: create >250KB JPEG, run `process_folder`, verify output ≤250KB
3. Dry-run Stage 1: paste sample WhatsApp message, verify structured JSON
4. End-to-end on one project: verify image in correct Wix collection with correct title/description
5. Re-run safety: run pipeline twice — Drive fetch must skip already-downloaded files

---

## Open Questions (resolve before/during implementation)

- Does client share via consistent Drive folder links, or does format vary?
- Is Wix site on a plan with API access? (smoke test confirms)
- Fill in `COLLECTION_IDS` in `config.py` after smoke test reveals collection UUIDs
