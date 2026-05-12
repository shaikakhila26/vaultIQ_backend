from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict
from dotenv import load_dotenv
import os

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '..', '.env'))

from agent import run_agent

app = FastAPI(title="TailorTalk Drive Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, str]] = []

class ChatResponse(BaseModel):
    response: str

@app.get("/")
def root():
    return {"status": "TailorTalk backend is running!"}

@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    try:
        response = run_agent(request.message, request.history)
        return ChatResponse(response=response)
    except Exception as e:
        error_msg = str(e)
        if "rate_limit" in error_msg or "429" in error_msg:
            return ChatResponse(response=" API rate limit reached. Please wait a few minutes and try again.")
        return ChatResponse(response=f" An error occurred: {error_msg[:200]}")