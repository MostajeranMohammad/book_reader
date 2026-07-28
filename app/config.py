import os
from pathlib import Path
from dotenv import load_dotenv

# Base directories
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BOOKS_DATA_DIR = DATA_DIR / "books"
STATIC_DIR = BASE_DIR / "app" / "static"
BOOKS_STATIC_DIR = STATIC_DIR / "books"

# Load environment variables from .env file (if present) before reading any settings.
# Values already present in the real process environment always take precedence.
load_dotenv(dotenv_path=BASE_DIR / ".env", override=False)

# Ensure required directories exist
BOOKS_DATA_DIR.mkdir(parents=True, exist_ok=True)
BOOKS_STATIC_DIR.mkdir(parents=True, exist_ok=True)

# OpenAI API Settings
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.xiaomimimo.com/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "mimo-v2.5-pro")

# Translation Worker Concurrency & Retry Settings
MAX_CONCURRENT_TRANSLATIONS = int(os.getenv("MAX_CONCURRENT_TRANSLATIONS", "8"))
MAX_TRANSLATION_RETRIES = int(os.getenv("MAX_TRANSLATION_RETRIES", "5"))
RETRY_BACKOFF_FACTOR = float(os.getenv("RETRY_BACKOFF_FACTOR", "1.5"))
# When the API reports rate limiting (HTTP 429 / "rate limit" errors), wait this many
# seconds before retrying instead of the normal exponential backoff.
RATE_LIMIT_RETRY_DELAY = float(os.getenv("RATE_LIMIT_RETRY_DELAY", "60"))

# Langfuse Settings
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_BASE_URL = os.getenv("LANGFUSE_BASE_URL", "http://localhost:3000")
LANGFUSE_TRACING_ENABLED = os.getenv("LANGFUSE_TRACING_ENABLED", "false").lower() in ("true", "1", "yes")

# App Server Settings
APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))
APP_RELOAD = os.getenv("APP_RELOAD", "true").lower() in ("true", "1", "yes")

# PDF Queue Settings (auto-processing of the pdf_queue/ folder)
PDF_QUEUE_DIR = Path(os.getenv("PDF_QUEUE_DIR", str(BASE_DIR / "pdf_queue")))
PDF_QUEUE_ENABLED = os.getenv("PDF_QUEUE_ENABLED", "true").lower() in ("true", "1", "yes")
PDF_QUEUE_SCAN_INTERVAL = int(os.getenv("PDF_QUEUE_SCAN_INTERVAL", "20"))
PDF_QUEUE_REGISTRY_PATH = Path(os.getenv("PDF_QUEUE_REGISTRY_PATH", str(DATA_DIR / "pdf_queue_registry.json")))

# Translation Prompt
SYSTEM_PROMPT = """You are a professional software engineering translator. Translate the given software engineering Markdown text from English to Persian (Farsi) adhering strictly to these rules:

1. DO NOT translate established technical jargon literally (e.g., API, Microservice, Framework, CI/CD, Container, Docker, Thread). Keep them in original English or use industry-standard Persian equivalents.
2. Translate technical concepts idiomatically and fluently (e.g., translate "Loose Coupling" to "کاهش وابستگی", NOT "کوپلینگ سست").
3. Include the original English term in parentheses next to the translation if it aids clarity.
4. Keep all Markdown formatting intact: code blocks, image links `![alt](url)`, table formats, bold/italic, headings (`#`, `##`), and bullet points.
5. Do NOT translate code blocks, terminal commands, or URL links inside image tags.

Example Pattern:
English Input: "API Gateway is a required tool for developing web frameworks."
Correct Persian Translation: "API Gatewayها یک ابزار ضروری برای توسعه فریمورکهای وب هستند."
Incorrect Translation: "دروازههای ورودی ابزارهای ضروری برای توسعه چارچوبهای تار عنکبوت هستند."
"""
