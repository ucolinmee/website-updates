"""
Central config: environment variables and Wix-specific constants.

Fill in COLLECTION_IDS after running smoke_test_wix.py — it prints
the collection IDs for each house type.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Anthropic ─────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = "claude-sonnet-4-6"

# ── Wix ───────────────────────────────────────────────────────────────────────
WIX_API_KEY: str = os.environ.get("WIX_API_KEY", "")
WIX_SITE_ID: str = os.environ.get("WIX_SITE_ID", "")
WIX_ACCOUNT_ID: str = os.environ.get("WIX_ACCOUNT_ID", "")

# Map house-type label (as it will appear in Wix title field) → Wix collection ID.
# Run smoke_test_wix.py to discover IDs, then fill these in.
COLLECTION_IDS: dict[str, str] = {
    # "5 Room BTO": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    # "5 Room Resale": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    # "4 Room BTO": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    # "Resale EM": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
}

# ── Image processing ──────────────────────────────────────────────────────────

# Wix per-image upload limit is 250 KB.
COMPRESS_THRESHOLD_BYTES: int = 250 * 1024

# JPEG compression quality floor — don't go below this to avoid visible degradation.
COMPRESS_QUALITY_FLOOR: int = 40

# Compression quality starting point and step size per iteration.
COMPRESS_QUALITY_START: int = 90
COMPRESS_QUALITY_STEP: int = 5

# ── Google Drive ──────────────────────────────────────────────────────────────
GOOGLE_CREDENTIALS_JSON: str = os.environ.get("GOOGLE_CREDENTIALS_JSON", "credentials.json")
# OAuth token is cached here after first login.
GOOGLE_TOKEN_JSON: str = "token.json"
GOOGLE_SCOPES: list[str] = ["https://www.googleapis.com/auth/drive.readonly"]

# ── Deduplication ─────────────────────────────────────────────────────────────

# Perceptual hash hamming distance threshold — pairs at or below this are duplicates.
DEDUP_HASH_THRESHOLD: int = 8

# ── Vision filtering ─────────────────────────────────────────────────────────

# Max images per Claude vision batch call.
FILTER_BATCH_SIZE: int = 20

# ── Cover image selection ─────────────────────────────────────────────────────

# Number of images sent to Claude for cover ranking.
COVER_CANDIDATE_COUNT: int = 10

# ── Wix upload ────────────────────────────────────────────────────────────────

# Seconds between image uploads to stay under rate limits.
UPLOAD_RATE_LIMIT_SLEEP: float = 0.1

WIX_UPLOAD_URL_ENDPOINT = "https://www.wixapis.com/site-media/v1/files/upload/url"
WIX_DATA_ITEMS_ENDPOINT = "https://www.wixapis.com/wix-data/v2/items"
