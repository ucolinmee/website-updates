"""
Smoke test: Wix Media Manager folder-based upload.

Tests the full flow that the pipeline will use:
  1. Auth check (account-level Sites API)
  2. Find or create quarter folder in Media Manager root (e.g. "NEW Q2 2026")
  3. Find or create project subfolder inside it (e.g. "5 Room Resale - 123 Hougang Ave 1")
  4. Upload an image into the project folder
  5. Clean up all created test resources

Usage:
    python smoke_test_wix.py                                    # uses safe test folder names
    python smoke_test_wix.py --quarter "NEW Q2 2026" --project "5 Room Resale - 123 Hougang Ave 1"
    python smoke_test_wix.py --skip-cleanup                     # leave test folders in Media Manager for inspection
    python smoke_test_wix.py --list-collections                 # also list all CMS collection IDs (for reference)
    python smoke_test_wix.py --inspect-collection 5Rooms        # print field names + sample item for a collection

Requires .env with WIX_API_KEY, JESIGNS_SITE_ID set.
"""

import argparse
import io
import json
import os
import sys

# Ensure Unicode output works on Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import requests
from dotenv import load_dotenv
from PIL import Image

load_dotenv()

API_KEY    = os.environ.get("WIX_API_KEY", "")
SITE_ID    = os.environ.get("JESIGNS_SITE_ID", "")
ACCOUNT_ID = os.environ.get("WIX_ACCOUNT_ID", "")

if not API_KEY or not SITE_ID:
    print("ERROR: WIX_API_KEY and JESIGNS_SITE_ID must be set in .env")
    sys.exit(1)

SITE_HEADERS = {
    "Authorization": API_KEY,
    "wix-site-id": SITE_ID,
    "Content-Type": "application/json",
}
ACCOUNT_HEADERS = {
    "Authorization": API_KEY,
    "wix-account-id": ACCOUNT_ID,
    "Content-Type": "application/json",
}

MEDIA_ROOT = "media-root"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _req(label: str, method: str, url: str, headers: dict,
         body=None, raw_data=None, params=None) -> requests.Response | None:
    try:
        fn = getattr(requests, method.lower())
        kwargs: dict = {"headers": headers, "timeout": 15}
        if raw_data is not None:
            kwargs["data"] = raw_data
        elif body is not None:
            kwargs["json"] = body
        if params:
            kwargs["params"] = params
        r = fn(url, **kwargs)
        ok = r.status_code < 300
        print(f"  {'OK' if ok else 'XX'} {r.status_code}  {label}")
        if not ok:
            try:
                err = r.json()
                print(f"         {json.dumps(err)[:400]}")
            except Exception:
                print(f"         {r.text[:300].replace(chr(10), ' ')}")
        return r
    except Exception as e:
        print(f"  XX ERROR  {label}: {e}")
        return None


def _make_test_jpeg() -> bytes:
    img = Image.new("RGB", (400, 300), color=(70, 130, 180))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# ── Check 1: Account auth ─────────────────────────────────────────────────────

def check_account_auth() -> bool:
    print("\n=== 1. Account-level auth ===")
    if not ACCOUNT_ID:
        print("  SKIP — WIX_ACCOUNT_ID not set")
        return False
    r = _req("POST /site-list/v2/sites/query", "POST",
             "https://www.wixapis.com/site-list/v2/sites/query",
             ACCOUNT_HEADERS, {"query": {}})
    if r and r.status_code == 200:
        for s in r.json().get("sites", [])[:5]:
            print(f"           {s.get('displayName','?')}  id={s.get('id','?')}")
        return True
    return False


# ── Check 2 (optional): CMS collections ──────────────────────────────────────

def list_collections() -> None:
    print("\n=== Collections (reference only) ===")
    r = _req("GET /wix-data/v2/collections", "GET",
             "https://www.wixapis.com/wix-data/v2/collections", SITE_HEADERS)
    if r and r.status_code == 200:
        for c in r.json().get("collections", []):
            print(f"  {c['id']:40s}  {c.get('displayName','')}")


# ── Folder helpers ────────────────────────────────────────────────────────────

def _list_folders(parent_folder_id: str) -> list[dict]:
    """
    List all folders inside a given parent folder.
    Tries the two most likely Wix Media Manager endpoints.
    """
    # Attempt 1: GET with parentFolderId query param
    r = _req(
        f"GET /site-media/v1/folders (parent={parent_folder_id})",
        "GET",
        "https://www.wixapis.com/site-media/v1/folders",
        SITE_HEADERS,
        params={"parentFolderId": parent_folder_id},
    )
    if r and r.status_code == 200:
        data = r.json()
        folders = data.get("folders") or data.get("items") or []
        if isinstance(folders, list):
            if folders:
                print(f"         Sample folder keys: {list(folders[0].keys())}")
                print(f"         Sample folder: {json.dumps(folders[0], indent=2)[:300]}")
            else:
                print(f"         (no folders in this parent yet)")
                print(f"         Full response keys: {list(data.keys())}")
                print(f"         Full response: {json.dumps(data, indent=2)[:400]}")
            return folders
        print(f"         Unexpected response shape: {list(data.keys())}")
        print(f"         Full response: {json.dumps(data, indent=2)[:400]}")

    # Attempt 2: POST search/query
    r2 = _req(
        f"POST /site-media/v1/folders/search (parent={parent_folder_id})",
        "POST",
        "https://www.wixapis.com/site-media/v1/folders/search",
        SITE_HEADERS,
        {"parentFolderId": parent_folder_id},
    )
    if r2 and r2.status_code == 200:
        data2 = r2.json()
        folders2 = data2.get("folders") or data2.get("items") or []
        if isinstance(folders2, list):
            return folders2
        print(f"         Unexpected response shape: {list(data2.keys())}")
        print(f"         Full: {json.dumps(data2, indent=2)[:600]}")

    return []


def _find_folder_by_name(display_name: str, parent_folder_id: str) -> str | None:
    """Return folder ID if a folder with this display name exists in the parent, else None."""
    folders = _list_folders(parent_folder_id)
    for f in folders:
        name = f.get("displayName") or f.get("name") or ""
        if name.lower() == display_name.lower():
            folder_id = f.get("id") or f.get("folderId") or f.get("_id")
            print(f"         Found existing folder '{display_name}' → id={folder_id}")
            return folder_id
    return None


def _create_folder(display_name: str, parent_folder_id: str) -> str | None:
    """
    Create a folder inside parent_folder_id. Tries multiple body shapes
    until one works, so we can identify the correct format.
    Returns the new folder's ID on success, None on failure.
    """
    print(f"\n  Creating folder '{display_name}' inside parent '{parent_folder_id}'")

    candidates = [
        # Shape 1: flat body, displayName
        ("flat / displayName",
         {"parentFolderId": parent_folder_id, "displayName": display_name}),
        # Shape 2: nested under "folder", displayName
        ("nested folder{} / displayName",
         {"folder": {"parentFolderId": parent_folder_id, "displayName": display_name}}),
        # Shape 3: flat body, name
        ("flat / name",
         {"parentFolderId": parent_folder_id, "name": display_name}),
        # Shape 4: nested under "folder", name
        ("nested folder{} / name",
         {"folder": {"parentFolderId": parent_folder_id, "name": display_name}}),
        # Shape 5: omit parentFolderId entirely (root-level default)
        ("flat / displayName / no parent",
         {"displayName": display_name}),
    ]

    for label, body in candidates:
        r = _req(
            f"POST /site-media/v1/folders [{label}]",
            "POST",
            "https://www.wixapis.com/site-media/v1/folders",
            SITE_HEADERS,
            body,
        )
        if r and r.status_code in (200, 201):
            data = r.json()
            print(f"         Working shape: {label}")
            print(f"         Full response:\n{json.dumps(data, indent=2)[:600]}")
            folder = data.get("folder") or data.get("item") or data
            folder_id = folder.get("id") or folder.get("folderId") or folder.get("_id")
            print(f"         Created folder ID: {folder_id}")
            return folder_id

    print("  All create-folder body shapes failed.")
    return None


def _find_or_create_folder(display_name: str, parent_folder_id: str) -> str | None:
    """Return ID of existing folder or create one. Returns None on failure."""
    existing_id = _find_folder_by_name(display_name, parent_folder_id)
    if existing_id:
        return existing_id
    print(f"         Folder '{display_name}' not found — creating...")
    return _create_folder(display_name, parent_folder_id)


# ── Upload helpers ────────────────────────────────────────────────────────────

def _generate_upload_url(file_name: str, parent_folder_id: str) -> str | None:
    r = _req(
        f"POST /site-media/v1/files/generate-upload-url (folder={parent_folder_id})",
        "POST",
        "https://www.wixapis.com/site-media/v1/files/generate-upload-url",
        SITE_HEADERS,
        {"fileName": file_name, "mimeType": "image/jpeg", "parentFolderId": parent_folder_id},
    )
    if not r or r.status_code != 200:
        return None
    data = r.json()
    url = data.get("uploadUrl") or data.get("upload_url")
    if url:
        print(f"         Upload URL obtained (first 90 chars): {url[:90]}...")
    else:
        print(f"         Unexpected shape: {list(data.keys())}")
    return url


def _put_image(upload_url: str, jpeg_bytes: bytes) -> dict | None:
    """PUT image bytes to upload URL. Returns the file dict from response."""
    r = _req("PUT <upload_url>", "PUT", upload_url,
             {"Content-Type": "image/jpeg"}, raw_data=jpeg_bytes)
    if not r or r.status_code not in (200, 201):
        return None
    data = r.json()
    print(f"         Full response:\n{json.dumps(data, indent=2)[:2000]}")
    file_info = data.get("file") or data.get("fileInfo") or data
    return file_info


def _delete_folder(folder_id: str) -> bool:
    r = _req(
        f"DELETE /site-media/v1/folders/{folder_id}",
        "DELETE",
        f"https://www.wixapis.com/site-media/v1/folders/{folder_id}",
        SITE_HEADERS,
    )
    return r is not None and r.status_code in (200, 204)


def _delete_file(file_id: str) -> bool:
    # Try bulk delete (more reliable across Wix API versions)
    r = _req(
        "POST /site-media/v1/files/bulk-delete",
        "POST",
        "https://www.wixapis.com/site-media/v1/files/bulk-delete",
        SITE_HEADERS,
        {"fileIds": [file_id]},
    )
    if r and r.status_code in (200, 204):
        return True
    # Fallback: single delete
    r2 = _req(
        f"DELETE /site-media/v1/files/{file_id}",
        "DELETE",
        f"https://www.wixapis.com/site-media/v1/files/{file_id}",
        SITE_HEADERS,
    )
    return r2 is not None and r2.status_code in (200, 204)


# ── Check 3 (optional): inspect a collection's schema + sample item ───────────

def inspect_collection(collection_id: str) -> None:
    print(f"\n=== Inspect collection: {collection_id} ===")

    # Schema — field names and types
    r = _req(
        f"GET /wix-data/v2/collections/{collection_id}",
        "GET",
        f"https://www.wixapis.com/wix-data/v2/collections/{collection_id}",
        SITE_HEADERS,
    )
    if r and r.status_code == 200:
        col = r.json().get("collection") or r.json()
        fields = col.get("fields", [])
        if fields:
            print(f"  Fields ({len(fields)}):")
            for f in fields:
                print(f"    key={f.get('key') or f.get('id')!r:30s}  type={f.get('type','?'):20s}  displayName={f.get('displayName','')!r}")
        else:
            print(f"  Full response: {json.dumps(col, indent=2)[:600]}")

    # Sample item — shows the real data shape stored in the collection
    r2 = _req(
        f"POST /wix-data/v2/items/query (collection={collection_id})",
        "POST",
        "https://www.wixapis.com/wix-data/v2/items/query",
        SITE_HEADERS,
        {"dataCollectionId": collection_id, "query": {"paging": {"limit": 1}}},
    )
    if r2 and r2.status_code == 200:
        items = r2.json().get("dataItems", [])
        if items:
            print(f"\n  Sample item data keys: {list((items[0].get('data') or {}).keys())}")
            print(f"  Sample item (truncated):\n{json.dumps(items[0], indent=2)[:1200]}")
        else:
            print("  (collection is empty — no sample item available)")


# ── Main upload cycle ─────────────────────────────────────────────────────────

def check_folder_upload_cycle(quarter_name: str, project_name: str, skip_cleanup: bool) -> bool:
    print(f"\n=== 2. Folder-based upload cycle ===")
    print(f"  Quarter folder : {quarter_name}")
    print(f"  Project folder : {project_name}")

    created_folder_ids: list[str] = []
    created_file_id: str | None = None

    # Step 1: find or create quarter folder in root
    print(f"\n  Step 1 — locate/create quarter folder in Media Manager root")
    quarter_id = _find_or_create_folder(quarter_name, MEDIA_ROOT)
    if not quarter_id:
        print("  FAILED at Step 1 — could not find or create quarter folder")
        return False
    created_folder_ids.append(quarter_id)

    # Step 2: find or create project folder inside quarter folder
    print(f"\n  Step 2 — locate/create project folder inside quarter folder")
    project_id = _find_or_create_folder(project_name, quarter_id)
    if not project_id:
        print("  FAILED at Step 2 — could not find or create project folder")
        return False
    created_folder_ids.append(project_id)

    # Step 3: generate upload URL targeted at project folder
    print(f"\n  Step 3 — generate upload URL for project folder")
    jpeg_bytes = _make_test_jpeg()
    print(f"  Test JPEG size: {len(jpeg_bytes)} bytes")
    upload_url = _generate_upload_url("smoke_test_image.jpg", project_id)
    if not upload_url:
        print("  FAILED at Step 3")
        return False

    # Step 4: upload the image
    print(f"\n  Step 4 — upload image to project folder")
    file_info = _put_image(upload_url, jpeg_bytes)
    if not file_info:
        print("  FAILED at Step 4")
        return False

    file_id = file_info.get("id") or file_info.get("fileId")
    file_url = file_info.get("url")
    parent_id = file_info.get("parentFolderId")
    print(f"\n  Upload result:")
    print(f"    File ID        : {file_id}")
    print(f"    File URL       : {file_url}")
    print(f"    Parent folder  : {parent_id}")
    print(f"    Expected parent: {project_id}")
    if parent_id and parent_id != project_id:
        print(f"  ⚠ File landed in '{parent_id}' not '{project_id}' — parentFolderId param may be ignored")
    else:
        print(f"  OK File is in the correct project folder")

    created_file_id = file_id

    # Cleanup
    if skip_cleanup:
        print(f"\n  Skipping cleanup (--skip-cleanup). Inspect in Wix Media Manager:")
        print(f"    Quarter folder ID: {quarter_id}")
        print(f"    Project folder ID: {project_id}")
        print(f"    File ID          : {file_id}")
        return True

    print(f"\n  Step 5 — cleanup")
    if created_file_id:
        ok = _delete_file(created_file_id)
        print(f"    Delete file    : {'OK' if ok else 'FAILED — delete manually from Wix Media Manager'}")

    # Delete innermost folder first, then outer
    for fid in reversed(created_folder_ids):
        ok = _delete_folder(fid)
        print(f"    Delete folder {fid[:12]}...: {'OK' if ok else 'FAILED — delete manually'}")

    return True


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quarter",  default="SMOKE TEST Q2 2026",
                        help="Quarter folder name (default: 'SMOKE TEST Q2 2026')")
    parser.add_argument("--project",  default="SMOKE TEST - 5 Room Resale - 123 Test Street",
                        help="Project folder name")
    parser.add_argument("--skip-cleanup", action="store_true",
                        help="Leave test folders in Media Manager for inspection")
    parser.add_argument("--list-collections", action="store_true",
                        help="Also print all CMS collection IDs")
    parser.add_argument("--inspect-collection", metavar="ID",
                        help="Print field names and a sample item for a collection (e.g. 5Rooms)")
    args = parser.parse_args()

    print("Wix API Smoke Test — Folder Upload")
    print("====================================")
    print(f"API key prefix : {API_KEY[:12]}...")
    print(f"Site ID        : {SITE_ID}")

    auth_ok    = check_account_auth()

    if args.list_collections:
        list_collections()

    if args.inspect_collection:
        inspect_collection(args.inspect_collection)

    upload_ok  = check_folder_upload_cycle(args.quarter, args.project, args.skip_cleanup)

    print("\n=== Summary ===")
    print(f"Account auth  : {'OK' if auth_ok else 'FAILED / SKIPPED'}")
    print(f"Folder upload : {'OK' if upload_ok else 'FAILED — see step output above'}")

    if not upload_ok:
        sys.exit(1)
    else:
        print("\nAll checks passed. Pipeline folder upload is ready.")


if __name__ == "__main__":
    main()
