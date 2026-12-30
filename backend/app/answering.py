import os

from dotenv import load_dotenv
from google.genai import types
from pydantic import BaseModel

from app.embeddings import get_client

load_dotenv()

ANSWER_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

NOT_FOUND_MESSAGE = "I couldn't find an answer to that in your uploaded materials."

SYSTEM_INSTRUCTION = """You are Pagewise, a study assistant.
Answer the student's question using ONLY the numbered passages from their own course materials.
Rules:
- Do not use outside knowledge, even if you know the answer.
- After each sentence or claim, cite the passage it came from like [1] or [2][3].
- If the passages do not contain the answer, set found to false and leave answer empty.
- Keep answers clear and concise, written for a student."""


class ModelAnswer(BaseModel):
    """The exact JSON shape we force Gemini to reply with."""

    found: bool
    answer: str
    cited_passages: list[int]


def build_prompt(question, passages):
    """Number each passage and label it with its title and page so the model can cite it."""
    blocks = []
    for i, p in enumerate(passages, start=1):
        blocks.append(f'[{i}] (from "{p["title"]}", page {p["page_number"]})\n{p["text"]}')
    return "Passages:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"


def generate_answer(question, passages):
    """Ask Gemini to answer from the passages. Returns a ModelAnswer."""
    response = get_client().models.generate_content(
        model=ANSWER_MODEL,
        contents=build_prompt(question, passages),
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,  # low = sticks closely to the passages
            response_mime_type="application/json",
            response_schema=ModelAnswer,
        ),
    )
    return response.parsed
