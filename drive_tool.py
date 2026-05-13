from googleapiclient.discovery import build
from google.oauth2 import service_account
import os
import json
from functools import lru_cache

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
SERVICE_ACCOUNT_FILE = os.path.join(os.path.dirname(__file__), 'service_account.json')

def get_drive_service():
    service_account_info = json.loads(
        os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    )

    creds = service_account.Credentials.from_service_account_info(
        service_account_info,
        scopes=SCOPES
    )

    return build(
        "drive",
        "v3",
        credentials=creds,
        cache_discovery=False
    )

def get_all_folder_ids(service, root_folder_id):
    """Recursively get all subfolder IDs and names under the root folder."""
    folders = []
    try:
        root_info = service.files().get(fileId=root_folder_id, fields="id, name").execute()
        folders.append({"id": root_folder_id, "name": root_info.get("name", "root")})
    except Exception:
        folders.append({"id": root_folder_id, "name": "root"})

    def recurse(folder_id):
        try:
            query = f"'{folder_id}' in parents " f"and mimeType = 'application/vnd.google-apps.folder' " f"and trashed=false"
            results = service.files().list(q=query, fields="files(id, name)").execute()
            for subfolder in results.get('files', []):
                folders.append({"id": subfolder["id"], "name": subfolder["name"]})
                recurse(subfolder["id"])
        except Exception as e:
            print(f"[Error] getting subfolders: {e}")

    recurse(root_folder_id)
    return folders

@lru_cache(maxsize=1)
def cached_folders(root_folder_id):
    print("[CACHE] Loading root folders...")
    service = get_drive_service()
    return get_all_folder_ids(service, root_folder_id)

@lru_cache(maxsize=20)
def cached_subfolders(folder_id):
    print(f"[CACHE] Loading subfolders for {folder_id}...")
    service = get_drive_service()
    return get_all_folder_ids(service, folder_id)

def search_drive_files(query: str) -> str:
    """Search Google Drive files recursively using a Drive API q parameter string."""
    try:
        service = get_drive_service()
        root_folder_id = os.getenv("GOOGLE_DRIVE_FOLDER_ID")

        all_folders = cached_folders(root_folder_id)
        folder_id_list = [f["id"] for f in all_folders]
        folder_name_map = {f["id"]: f["name"] for f in all_folders}

        print(f"[DEBUG] Searching across {len(all_folders)} folders: {folder_id_list}")

        folder_conditions = " or ".join([f"'{fid}' in parents" for fid in folder_id_list])
        full_query = f"({folder_conditions}) and ({query}) and trashed=false"
        print(f"[DEBUG] Full query: {full_query}")

        results = service.files().list(
            q=full_query,
            pageSize=15,
            fields="files(id, name, mimeType, modifiedTime, webViewLink, parents)"
        ).execute()

        files = results.get('files', [])
        print(f"[DEBUG] Found {len(files)} files")

        if not files:
            return "No files found matching your search criteria."

        return format_files(files, folder_name_map)

    except Exception as e:
        return f"Error searching Drive: {str(e)}"


def search_files_in_folder(folder_name: str, file_query: str = "") -> str:
    """Search files inside a specific named subfolder."""
    try:
        service = get_drive_service()
        root_folder_id = os.getenv("GOOGLE_DRIVE_FOLDER_ID")

        all_folders = cached_folders(root_folder_id)
        folder_name_map = {f["id"]: f["name"] for f in all_folders}

        # Find the folder by name (case-insensitive)
        matched = [f for f in all_folders if f["name"].lower() == folder_name.lower()]
        if not matched:
            # Try partial match
            matched = [f for f in all_folders if folder_name.lower() in f["name"].lower()]
        if not matched:
            available = ", ".join([f["name"] for f in all_folders])
            return f"Folder '{folder_name}' not found. Available folders: {available}"

        target_folder = matched[0]
        target_id = target_folder["id"]
        print(f"[DEBUG] Searching in folder: {target_folder['name']}")

        # Get all subfolders of the target folder too
        sub_folders = cached_subfolders(target_id)
        sub_folder_ids = [f["id"] for f in sub_folders]
        # Update folder name map
        for f in sub_folders:
            folder_name_map[f["id"]] = f["name"]

        folder_conditions = " or ".join([f"'{fid}' in parents" for fid in sub_folder_ids])

        if file_query:
            full_query = f"({folder_conditions}) and ({file_query}) and trashed=false"
        else:
            full_query = f"({folder_conditions}) and mimeType != 'application/vnd.google-apps.folder' and trashed=false"

        print(f"[DEBUG] Folder search query: {full_query}")

        results = service.files().list(
            q=full_query,
            pageSize=15,
            fields="files(id, name, mimeType, modifiedTime, webViewLink, parents)"
        ).execute()

        files = results.get('files', [])
        print(f"[DEBUG] Found {len(files)} files in folder '{target_folder['name']}'")

        if not files:
            return f"No files found in folder '{target_folder['name']}'."

        return f"Files in folder '{target_folder['name']}':\n\n" + format_files(files, folder_name_map)

    except Exception as e:
        return f"Error searching folder: {str(e)}"


def format_files(files, folder_name_map):
    type_map = {
        'application/pdf': 'PDF',
        'application/vnd.google-apps.document': 'Google Doc',
        'application/vnd.google-apps.spreadsheet': 'Google Sheet',
        'application/vnd.google-apps.presentation': 'Google Slides',
        'application/vnd.google-apps.folder': 'Folder',
        'image/jpeg': 'Image (JPEG)',
        'image/jpg': 'Image (JPG)',
        'image/png': 'Image (PNG)',
        'image/gif': 'Image (GIF)',
        'image/webp': 'Image (WEBP)',
        'video/mp4': 'Video (MP4)',
        'text/x-sh': 'Shell Script',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'Word Document (.docx)',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'Excel Spreadsheet (.xlsx)',
    }

    output = f"Found {len(files)} file(s):\n\n"
    for f in files[:10]:
        mime = f.get('mimeType', '')
        readable_type = type_map.get(mime, mime.split('/')[-1])
        parent_id = f.get('parents', [None])[0]
        parent_name = folder_name_map.get(parent_id, 'Unknown folder')

        file_link = f.get(
            "webViewLink",
            f"https://drive.google.com/file/d/{f['id']}/view"
        )

        output += (
            f"📄 **{f['name']}**\n"
            f"Type: {readable_type}\n"
            f"Folder: {parent_name}\n"
            f"Modified: {f.get('modifiedTime', 'N/A')[:10]}\n"
            f"Link: {file_link}\n\n"
        )

    return output