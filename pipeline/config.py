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
WIX_SITE_ID: str = os.environ.get("JESIGNS_SITE_ID", "")
WIX_ACCOUNT_ID: str = os.environ.get("WIX_ACCOUNT_ID", "")

# Wix collection IDs (id field from the Data Collections API).
# These are the raw collection IDs discovered by smoke_test_wix.py.
COLLECTION_IDS: dict[str, str] = {
    "2-Room": "2-Room",
    "3-Room": "3-Room",
    "3 Gen": "3Gen",
    "4-Room": "4-Room",
    "5 Rooms": "5Rooms",
    "Condo, Landed, Commercial": "CondoLandedCommercial",
    "Executive Apartment": "ExecutiveApartment",
    "Executive Maisonette": "ExecutiveApartmentMaisonette",
    "Jumbo": "Jumbo",
}

# Maps the full house-type string from WhatsApp (used as the Wix item title)
# to the corresponding Wix collection ID key above.
# Add rows here as new phrasing appears in client messages.
HOUSE_TYPE_TO_COLLECTION: dict[str, str] = {
    # 2-Room
    "2 Room BTO":       "2-Room",
    "2 Room Resale":    "2-Room",
    "2-Room BTO":       "2-Room",
    "2-Room Resale":    "2-Room",
    # 3-Room
    "3 Room BTO":       "3-Room",
    "3 Room Resale":    "3-Room",
    "3-Room BTO":       "3-Room",
    "3-Room Resale":    "3-Room",
    # 3-Gen
    "3 Gen":            "3 Gen",
    "3Gen":             "3 Gen",
    "3-Gen":            "3 Gen",
    # 4-Room
    "4 Room BTO":       "4-Room",
    "4 Room Resale":    "4-Room",
    "4-Room BTO":       "4-Room",
    "4-Room Resale":    "4-Room",
    # 5-Room
    "5 Room BTO":       "5 Rooms",
    "5 Room Resale":    "5 Rooms",
    "5-Room BTO":       "5 Rooms",
    "5-Room Resale":    "5 Rooms",
    "5 Rooms":          "5 Rooms",
    # Executive Apartment
    "Executive Apartment": "Executive Apartment",
    "EA":                  "Executive Apartment",
    # Executive Maisonette
    "Executive Maisonette": "Executive Maisonette",
    "Resale EM":            "Executive Maisonette",
    "EM":                   "Executive Maisonette",
    # Jumbo
    "Jumbo":            "Jumbo",
    "Jumbo Flat":       "Jumbo",
    # Condo / Landed / Commercial
    "Condo":            "Condo, Landed, Commercial",
    "Landed":           "Condo, Landed, Commercial",
    "Commercial":       "Condo, Landed, Commercial",
    "Condo, Landed, Commercial": "Condo, Landed, Commercial",
}


def get_collection_id(house_type: str) -> str:
    """
    Look up the Wix collection ID for a given house_type string.
    Tries exact match first, then case-insensitive match.
    Raises KeyError with a helpful message if no match found.
    """
    if house_type in HOUSE_TYPE_TO_COLLECTION:
        key = HOUSE_TYPE_TO_COLLECTION[house_type]
        return COLLECTION_IDS[key]

    # Case-insensitive fallback
    lower = house_type.lower()
    for k, v in HOUSE_TYPE_TO_COLLECTION.items():
        if k.lower() == lower:
            return COLLECTION_IDS[v]

    known = ", ".join(f'"{k}"' for k in HOUSE_TYPE_TO_COLLECTION)
    raise KeyError(
        f"No collection mapping for house_type '{house_type}'. "
        f"Add it to HOUSE_TYPE_TO_COLLECTION in pipeline/config.py. "
        f"Known types: {known}"
    )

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
# Subfolder name inside each client Drive folder that contains the watermarked images.
DRIVE_EDITED_SUBFOLDER: str = "Edited with Logo"

# ── Focal Collective ──────────────────────────────────────────────────────────
# Any valid email — Pixieset uses it for download tracking only.
FOCAL_DOWNLOAD_EMAIL: str = os.environ.get("FOCAL_DOWNLOAD_EMAIL", "")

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

WIX_UPLOAD_URL_ENDPOINT = "https://www.wixapis.com/site-media/v1/files/generate-upload-url"
WIX_FOLDERS_ENDPOINT    = "https://www.wixapis.com/site-media/v1/folders"
WIX_DATA_ITEMS_ENDPOINT = "https://www.wixapis.com/wix-data/v2/items"

# API field keys for the portfolio collections.
# Verify with: python smoke_test_wix.py --inspect-collection 5Rooms
COLLECTION_TITLE_FIELD   = "title"    # key for the "Name" column
COLLECTION_GALLERY_FIELD = "gallery"  # key for the gallery column
