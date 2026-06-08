# Wix Portfolio Automation

Automates the end-to-end workflow for uploading interior design project photos to a Wix portfolio site — from downloading client images to creating CMS collection items.

---

## Workflow overview

```
1. download.py   — Download images from Google Drive / Focal Collective
   ↓
   (manually review images, remove unwanted ones, mark start1 for cover)
   ↓
2. main.py       — Compress, rename, and upload to Wix
```

Both scripts read the same JSON batch file, so you only create one file per quarter.

---

## Prerequisites

### Python environment (WSL)

This project runs in WSL (Ubuntu). Open a terminal, switch to the project directory, and activate the virtual environment:

```bash
wsl
cd /mnt/c/Users/Colin/Documents/Colin/Coding/website-updates
source .venv/bin/activate
```

Install dependencies (first time only):

```bash
pip install -r requirements.txt
playwright install chromium
sudo $(which python3) -m playwright install-deps chromium
```

### Environment variables

Create a `.env` file in the project root:

```
WIX_API_KEY=your_wix_api_key
JESIGNS_SITE_ID=your_wix_site_id
WIX_ACCOUNT_ID=your_wix_account_id
FOCAL_DOWNLOAD_EMAIL=your@email.com
GOOGLE_CREDENTIALS_JSON=credentials.json
```

### Google Drive OAuth (first time only)

Place your `credentials.json` (from Google Cloud Console) in the project root. On first run, `download.py` will print an auth URL — open it in your browser and grant access. The token is cached to `token.json` for future runs.

---

## Input JSON format

Create one batch file per quarter (e.g. `q2_2026.json`). Both `download.py` and `main.py` use this same file.

```json
{
  "parent":     "C:/Users/Colin/Downloads/Q2'26 Updates",
  "wix-parent": "Q2 2026",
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

| Field | Required by | Description |
|---|---|---|
| `parent` | both | Local folder where project subfolders are downloaded |
| `wix-parent` | `main.py` | Quarter folder name in Wix Media Manager |
| `name` | both | Project subfolder name and rename prefix |
| `house-type` | `main.py` | Wix collection to insert into (see list below) |
| `type` | `download.py` | Source type: `g-drive` or `focal` |
| `link` | `download.py` | Shared folder URL |
| `pin` | `download.py` | PIN for Focal Collective galleries |

### Supported house types

`2 Room Resale`, `2 Room BTO`, `3 Room Resale`, `3 Room BTO`, `3 Gen`, `4 Room Resale`, `4 Room BTO`, `5 Room Resale`, `5 Room BTO`, `Executive Apartment`, `Executive Maisonette`, `Resale EM`, `Jumbo`, `Condo`, `Landed`, `Commercial`

---

## Step 1 — Download images

```bash
python download.py --input batch/q2_26.json
```

Downloads images for each project into `<parent>/<name>/`:
- **Google Drive** (`g-drive`): downloads from the `Edited with Logo` subfolder
- **Focal Collective** (`focal`): automates the Pixieset gallery download form using a headless browser

Use `--dry-run` to preview without downloading.

**After downloading:**
1. Open each project folder and remove any unwanted images
2. If you want a specific image as the cover (first in gallery), rename it to `start1.jpg`

---

## Step 2 — Process and upload

```bash
python main.py --input batch/q2_26.json
```

For each project:
1. **Compress** any images over 250 KB (Wix upload limit) by reducing JPEG quality iteratively
2. **Rename** all images sequentially: `<project-name>-000.jpg`, `<project-name>-001.jpg`, …
   - If `start1.jpg` exists, it becomes `-000` (cover slot)
3. **Preview table** is shown — confirm before any Wix writes
4. **Upload** images to Wix Media Manager under `<wix-parent>/<project-name>/`
5. **Insert** a CMS collection item with the project name and gallery

Use `--dry-run` to preview the processing and upload plan without writing to Wix.

---

## Pipeline modules

| File | Purpose |
|---|---|
| `pipeline/stage1_gdrive.py` | Google Drive download |
| `pipeline/stage2_focal.py` | Focal Collective (Pixieset) download via Playwright |
| `pipeline/stage3_process.py` | Image compression and sequential rename |
| `pipeline/stage4_upload.py` | Wix Media Manager upload + CMS collection insert |
| `pipeline/config.py` | API keys, collection IDs, constants |
| `pipeline/utils.py` | Path resolution (Windows ↔ WSL) |

---

## Troubleshooting

**Focal Collective download fails with Cloudflare error**
The stealth browser should bypass this automatically. If it starts failing again, check if `playwright-stealth` has an update.

**Wix upload returns 401**
Check that `WIX_API_KEY` and `JESIGNS_SITE_ID` are set correctly in `.env`.

**Google Drive OAuth prompt appears again**
Delete `token.json` and re-authenticate, or check that your Google Cloud app is still in the correct state.

**`house-type` not recognised**
Add a mapping for the new phrasing in `HOUSE_TYPE_TO_COLLECTION` in `pipeline/config.py`.
