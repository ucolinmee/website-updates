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
python download.py --input batch/q3_26.json
```

- Manually review the downloaded folders in `C:/Users/Colin/Downloads/Q3'26 Updates/`
- Delete any unwanted images
- Rename the cover image to `start1.jpg` in each project folder

### 3. Process and upload to Wix

```bash
python main.py --input batch/q3_26.json
```

Confirm the preview table when prompted. Images are compressed, renamed, uploaded to Wix Media Manager, and added to the CMS collection.

---

## Useful flags

| Command | What it does |
|---|---|
| `python download.py --input batch.json --dry-run` | Preview downloads without fetching |
| `python main.py --input batch.json --dry-run` | Preview processing + upload without writing |
| `python main.py --input batch.json --skip-processing` | Skip compress/rename, go straight to upload |
| `python main.py --input batch.json --skip-upload` | Compress/rename only, don't touch Wix |

---

## Supported house types

`2 Room Resale`, `2 Room BTO`, `3 Room Resale`, `3 Room BTO`, `3 Gen`, `4 Room Resale`, `4 Room BTO`, `5 Room Resale`, `5 Room BTO`, `Executive Apartment`, `Executive Maisonette` / `Resale EM`, `Jumbo`, `Condo`, `Landed`, `Commercial`

If a new house type appears, add it to `HOUSE_TYPE_TO_COLLECTION` in `pipeline/config.py`.
