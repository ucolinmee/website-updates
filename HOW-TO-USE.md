# Quick Usage Guide

## Setup (first time only)

```bash
wsl
cd /mnt/c/Users/Colin/Documents/Colin/Coding/website-updates
source .venv/bin/activate
```

If the venv is missing:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
sudo $(which python3) -m playwright install-deps chromium
```

---

## Every quarter

### 1. Create a batch JSON file

Copy `batch/adhoc.json` as a reference. Save it as e.g. `batch/q3_26.json`:

```json
{
  "parent":     "C:/Users/Colin/Downloads/Q3'26 Updates",
  "wix-parent": "Q3 2026",
  "downloads": [
    {
      "name":       "5 Room Resale - 123 Abc Street",
      "house-type": "5 Room Resale",
      "type":       "g-drive",
      "link":       "https://drive.google.com/drive/folders/..."
    },
    {
      "name":       "Resale EM - 456 Sengkang Road",
      "house-type": "Executive Maisonette",
      "type":       "focal",
      "link":       "https://focalcollective.pixieset.com/...",
      "pin":        1234
    }
  ]
}
```

### 2. Download images

```bash
python3 download.py --input batch/adhoc.json
```

- Manually review the downloaded folders in `C:/Users/Colin/Downloads/Q3'26 Updates/`
- Delete any unwanted images
- Rename the cover image to `start1.jpg` in each project folder

### 3. Process and upload to Wix

```bash
python3 main.py --input batch/adhoc.json
```

Confirm the preview table when prompted. Images are compressed, renamed, uploaded to Wix Media Manager, and added to the CMS collection.

---

## Useful flags

| Command | What it does |
|---|---|
| `python3 download.py --input batch.json --dry-run` | Preview downloads without fetching |
| `python3 main.py --input batch.json --dry-run` | Preview processing + upload without writing |
| `python3 main.py --input batch.json --skip-processing` | Skip compress/rename, go straight to upload |
| `python3 main.py --input batch.json --skip-upload` | Compress/rename only, don't touch Wix |

---

## Troubleshooting

### `invalid_grant: Bad Request` when downloading from Google Drive

Google's OAuth refresh token has expired or been revoked. This commonly happens if the
Google Cloud OAuth consent screen is still in **Testing** mode, where refresh tokens
expire after 7 days.

Fix:
1. Delete `token.json` (keep `credentials.json` — that's the app's client ID/secret, still valid)
2. Re-run `python3 download.py --input batch/<file>.json`
3. A browser window will open — log in and re-consent. A new `token.json` is written automatically.

If this keeps happening every ~week, the permanent fix is publishing the OAuth consent
screen in Google Cloud Console so refresh tokens don't expire on a 7-day cycle.

### Downloaded images are missing after a "successful" run

If `"parent"` in the batch JSON points to a folder that doesn't exist yet (e.g. a new
`... pt3` folder you haven't created), the download used to create it in the wrong place
when run under WSL — as a literal folder relative to the repo root instead of on the real
Windows drive. This is fixed as of `pipeline/utils.py`'s `resolve_or_create_path`, so new
runs will create the destination correctly under `C:/Users/...`. If you ever see this
again, check for a stray `C:` folder inside the repo root.

---

## Supported house types

`2 Room Resale`, `2 Room BTO`, `3 Room Resale`, `3 Room BTO`, `3 Gen`, `4 Room Resale`, `4 Room BTO`, `5 Room Resale`, `5 Room BTO`, `Executive Apartment`, `Executive Maisonette` / `Resale EM`, `Jumbo`, `Condo`, `Landed`, `Commercial`

If a new house type appears, add it to `HOUSE_TYPE_TO_COLLECTION` in `pipeline/config.py`.
