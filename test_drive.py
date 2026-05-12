import os
from dotenv import load_dotenv
load_dotenv('../.env')

from drive_tool import search_drive_files

print("FOLDER_ID:", os.getenv("GOOGLE_DRIVE_FOLDER_ID"))
result = search_drive_files("mimeType = 'application/pdf'")
print(result)