import os
from dotenv import load_dotenv

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_APP_DIR)
_PROJECT_ROOT = os.path.dirname(_BACKEND_DIR)

# Load environment variables from project root .env and backend/.env if present
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"), override=True)
load_dotenv(os.path.join(_BACKEND_DIR, ".env"), override=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
WORKSPACE_DIR = os.path.join(_PROJECT_ROOT, "workspace")
