import os
import time
from langchain_groq import ChatGroq
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.prebuilt import create_react_agent
from drive_tool import search_drive_files, search_files_in_folder
import re
from datetime import datetime

@tool
def drive_search(query: str) -> str:
    """
    Search for files across ALL folders in Google Drive using a Drive API query string.
    Use this for general searches not limited to a specific folder.

    Query syntax:
    - name contains 'keyword'  → partial name match
    - name = 'exact name'      → exact name match
    - mimeType = 'application/pdf'  → PDFs
    - mimeType = 'application/vnd.google-apps.document' → Google Docs
    - mimeType = 'application/vnd.google-apps.spreadsheet' → Google Sheets
    - mimeType = 'application/vnd.google-apps.folder' → Folders
    - mimeType = 'image/jpeg' or mimeType = 'image/png' → Images
    - mimeType = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' → Excel
    - mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' → Word
    - mimeType = 'video/mp4' → Videos
    - fullText contains 'keyword' → search inside file content
    - modifiedTime > 'YYYY-MM-DDTHH:MM:SS' → date filter
    """
    return search_drive_files(query)


@tool
def folder_search(folder_name: str, file_query: str = "") -> str:
    """
    Search for files INSIDE a specific named folder.
    Use this when the user mentions a specific folder name like 'pics', 'invoices', 'bounceup' etc.
    
    Args:
        folder_name: The name of the folder to search in (e.g. 'pics', 'invoices', 'tmp')
        file_query: Optional Drive API query to filter files within the folder
                   e.g. "mimeType = 'image/png'" or "name contains 'report'"
                   Leave empty to get ALL files in the folder.
    """
    return search_files_in_folder(folder_name, file_query)


SYSTEM_PROMPT = """You are a Google Drive file search assistant.

You have TWO tools:
1. drive_search(query) — searches ALL folders. Use for general searches.
2. folder_search(folder_name, file_query) — searches INSIDE a specific folder by name. Use when user mentions a folder name.

IMPORTANT: When user says "find files in X folder" or "show me X folder contents", use folder_search with folder_name=X.
Never manually construct parent IDs — folder_search handles that automatically.

Query syntax for file_query:
- mimeType = 'application/pdf'  for PDFs
- mimeType = 'image/jpeg' or mimeType = 'image/png'  for images
- mimeType = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'  for Excel
- mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'  for Word docs
- mimeType = 'video/mp4'  for videos
- name contains 'keyword'  for name search
- Leave file_query empty to get ALL files in the folder

Available folder names: pics, invoices, bounceup, qr codes, party packages, tmp"""


llm = ChatGroq(
        model="llama-3.1-8b-instant",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0
    )

agent = create_react_agent(
        model=llm,
        tools=[drive_search, folder_search],
        prompt=SYSTEM_PROMPT
    )

def safe_agent_call(messages):
    retries = 3

    for i in range(retries):
        try:
            return agent.invoke({"messages": messages})

        except Exception as e:
            error = str(e).lower()

            if "rate_limit" in error or "429" in error:
                wait_time = 2 ** i
                print(f"[RATE LIMIT] Retrying in {wait_time} sec...")
                time.sleep(wait_time)
            elif "decommissioned" in error:
                raise Exception(
                    "Groq model is deprecated. Switch to llama-3.1-8b-instant."
                )
            else:
                raise e

    raise Exception("Rate limit exceeded after multiple retries")

def run_agent(user_input: str, chat_history: list) -> str:
    
    query_lower = user_input.lower()
    date_match = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', user_input)

    if date_match:
        month, day, year = date_match.groups()

        try:
            formatted_date = datetime(
                int(year),
                int(month),
                int(day)
            ).strftime("%Y-%m-%dT00:00:00")

            next_day = datetime(
                int(year),
                int(month),
                int(day)
            ).replace(hour=23, minute=59, second=59).strftime("%Y-%m-%dT23:59:59")

            query = (
                f"modifiedTime >= '{formatted_date}' "
                f"and modifiedTime <= '{next_day}'"
            )

            print(f"[FAST PATH] Date search query: {query}")

            return search_drive_files(query)

        except Exception as e:
            print("Date parsing error:", e)
    known_folders = [
        "pics",
        "invoices",
        "bounceup",
        "qr codes",
        "party packages",
        "tmp"
    ]
    for folder in known_folders:
        if folder in query_lower:
            print(f"[FAST PATH] Direct folder search for: {folder}")
            return search_files_in_folder(folder)
    if "pdf" in query_lower:
        return search_drive_files(
            "mimeType='application/pdf'"
        )

    if "image" in query_lower or "photos" in query_lower:
        return search_drive_files(
            "mimeType='image/png' or mimeType='image/jpeg'"
        )

    if "excel" in query_lower or "spreadsheet" in query_lower:
        return search_drive_files(
            "mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'"
        )

    if "word" in query_lower or "doc" in query_lower:
        return search_drive_files(
            "mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document'"
        )


    messages = []
    recent_history = chat_history[-4:] 
    for msg in recent_history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        else:
            messages.append(AIMessage(content=msg["content"]))
    messages.append(HumanMessage(content=user_input))

    result = safe_agent_call(messages)
    all_messages = result["messages"]

    
    tool_outputs = []
    for m in all_messages:
        if isinstance(m, ToolMessage) and m.content:
            tool_outputs.append(m.content)

    
    if tool_outputs:
        combined = "\n\n".join(tool_outputs)
        if "Found" in combined or "No files" in combined or "Files in folder" in combined:
            return combined + "\n\n---\n💬 Would you like to refine your search or find something else?"
        return combined

    ai_messages = [m for m in all_messages if isinstance(m, AIMessage) and m.content]
    return ai_messages[-1].content if ai_messages else "Sorry, I couldn't process that."