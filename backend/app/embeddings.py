import math
import time

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv()  # reads GEMINI_API_KEY from the .env file in backend/

EMBEDDING_MODEL = "gemini-embedding-001"
DIMENSIONS = 1536  # must match vector(1536) in schema.sql
BATCH_SIZE = 100  # Gemini accepts up to 100 texts per request

_client = None


def get_client():
    global _client
    if _client is None:
        _client = genai.Client()  # picks up GEMINI_API_KEY automatically
    return _client


def _normalize(vector):
    """Scale a vector to length 1. Google recommends this when you ask for fewer than 3072 numbers."""
    length = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / length for x in vector]


def _embed_batch(batch, task_type, retries=5):
    """Embed one batch. If we hit the free tier's rate limit (error 429), wait and try again."""
    for attempt in range(retries):
        try:
            result = get_client().models.embed_content(
                model=EMBEDDING_MODEL,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=task_type, output_dimensionality=DIMENSIONS
                ),
            )
            return [_normalize(e.values) for e in result.embeddings]
        except errors.APIError as e:
            if e.code == 429 and attempt < retries - 1:
                wait = 15 * (attempt + 1)  # 15s, 30s, 45s, ...
                print(f"Rate limited by Gemini, waiting {wait}s...")
                time.sleep(wait)
            else:
                raise


def embed_texts(texts, task_type="RETRIEVAL_DOCUMENT"):
    """Turn a list of strings into a list of embeddings (lists of 1536 floats).

    task_type tells Gemini how the text will be used:
      RETRIEVAL_DOCUMENT for passages we store, RETRIEVAL_QUERY for a student's question.
    """
    vectors = []
    for i in range(0, len(texts), BATCH_SIZE):
        vectors.extend(_embed_batch(texts[i : i + BATCH_SIZE], task_type))
    return vectors


def to_pgvector(vector):
    """pgvector accepts text like '[0.1,0.2,...]', which we cast with ::vector in SQL."""
    return "[" + ",".join(str(x) for x in vector) + "]"
