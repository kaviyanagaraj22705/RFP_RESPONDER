"""Central configuration. Secrets come only from environment variables (.env)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # dotenv optional
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

PROJECT_NAME = "SAP RFP Responder – Customer-Specific SAP Solution Drafting"
TEAM = ["N. Kaviyasri", "A. P. Vasupradaa"]

# Allow tests to relocate all storage via env var.
PRIVATE_DIR = Path(os.getenv("RFP_PRIVATE_DIR", BASE_DIR / "private_data"))
ORIGINAL_DOCS_DIR = PRIVATE_DIR / "original_documents"
EXTRACTED_TEXT_DIR = PRIVATE_DIR / "extracted_text"
VECTOR_INDEX_DIR = PRIVATE_DIR / "vector_index"
CONF_META_DIR = PRIVATE_DIR / "confidential_metadata"

STORAGE_DIR = Path(os.getenv("RFP_STORAGE_DIR", BASE_DIR / "storage"))
LOG_DIR = STORAGE_DIR / "logs"
DB_PATH = STORAGE_DIR / "rfp_responder.db"
PUBLIC_INDEX_DIR = STORAGE_DIR / "public_index"
EXPORT_DIR = BASE_DIR / "exports"

DATA_DIR = BASE_DIR / "data"
MOCK_RFP_DIR = DATA_DIR / "mock_rfp"
MOCK_REF_DIR = DATA_DIR / "mock_sap_references"
SAP_GUIDANCE_DIR = DATA_DIR / "sap_guidance"      # public SAP documentation supplied by the user
MOCK_DATA_DIR = DATA_DIR / "mock_data"
PROMPT_DIR = BASE_DIR / "prompts"

# --- LLM (external) ---
LLM_ENABLED = os.getenv("LLM_ENABLED", "false").lower() == "true"
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "baidu/ernie-5.5-flash-preview:free")
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "")   # tried once if the main model fails or is rate-limited
LLM_MAX_RETRIES = 1          # our own retries (the SDK's hidden retries are disabled)
LLM_TIMEOUT_S = 30           # per attempt; worst case about 1 minute per call

# Future company-authorized private inference. Disabled by default; never bypasses external deny policy.
PRIVATE_LLM_ENABLED = os.getenv("PRIVATE_LLM_ENABLED", "false").lower() == "true"
PRIVATE_LLM_BASE_URL = os.getenv("PRIVATE_LLM_BASE_URL", "")
PRIVATE_LLM_AUTHORIZATION_REF = os.getenv("PRIVATE_LLM_AUTHORIZATION_REF", "")

# Optional AI refinement of requirement extraction (slow on free models). Local extraction is the default.
AI_EXTRACTION_ENABLED = os.getenv("AI_EXTRACTION_ENABLED", "false").lower() == "true"

# AI-assisted feedback loop: sends ONLY reviewer-approved sanitized guidance through the gateway.
AI_FEEDBACK_ENABLED = os.getenv("AI_FEEDBACK_ENABLED", "false").lower() == "true"

# --- Production hardening ---
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").lower() == "true"       # local accounts + roles
DB_ENCRYPTION_KEY = os.getenv("DB_ENCRYPTION_KEY", "")                      # SQLCipher key (never stored by the app)

# --- Documents / embeddings ---
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "15"))
ALLOWED_UPLOAD_EXT = {".pdf", ".docx"}
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_ID = "all-MiniLM-L6-v2"
# Production: bundle the weights (scripts/download_embedding_model.py) and load them from disk, no network needed.
EMBEDDING_MODEL_DIR = Path(os.getenv("EMBEDDING_MODEL_DIR") or BASE_DIR / "models" / "all-MiniLM-L6-v2")
EMBEDDING_OFFLINE = os.getenv("EMBEDDING_OFFLINE", "false").lower() == "true"   # never touch the network
# Optional hosted Hugging Face embeddings, PUBLIC/MOCK content ONLY (never confidential). Off by default.
HF_EMBEDDING_ENABLED = os.getenv("HF_EMBEDDING_ENABLED", "false").lower() == "true"
HF_API_TOKEN = os.getenv("HF_API_TOKEN", "")
HF_EMBEDDING_URL = os.getenv(
    "HF_EMBEDDING_URL",
    "https://router.huggingface.co/hf-inference/models/sentence-transformers/all-MiniLM-L6-v2/pipeline/feature-extraction")
CHUNK_WORDS = 180
CHUNK_OVERLAP = 30


def ensure_dirs() -> None:
    for d in (ORIGINAL_DOCS_DIR, EXTRACTED_TEXT_DIR, VECTOR_INDEX_DIR, CONF_META_DIR,
              LOG_DIR, PUBLIC_INDEX_DIR, EXPORT_DIR):
        d.mkdir(parents=True, exist_ok=True)
