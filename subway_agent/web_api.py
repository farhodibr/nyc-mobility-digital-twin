"""HTTP endpoints for the capstone assistant."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from gemini_demo import answer_with_evidence
from incident_lookup import get_subway_incident


app = FastAPI(title="NYC Uber and Lyft Forecasting and Subway Research Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://farhodibr.github.io", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    page_context: str = Field(default="", max_length=3000)
    previous_turn: str = Field(default="", max_length=2400)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/ask")
def ask(body: Question) -> dict:
    question = body.question.strip()
    if not question:
        return {"answer": "Enter a question about the capstone."}
    return answer_with_evidence(question, body.page_context, body.previous_turn)


@app.get("/api/incidents")
def incident(incident_id: int) -> dict:
    return get_subway_incident(incident_id=incident_id)
