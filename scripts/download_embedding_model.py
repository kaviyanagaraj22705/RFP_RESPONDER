"""Bundle the embedding model for production (no network needed at run time).

Run once on a machine with internet:   python scripts/download_embedding_model.py
Then copy the resulting 'models/all-MiniLM-L6-v2' folder next to the app (or set EMBEDDING_MODEL_DIR) and,
if the server has no internet, set EMBEDDING_OFFLINE=true. Only the public model weights are downloaded;
no document text is involved.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import settings  # noqa: E402


def main():
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(settings.EMBEDDING_MODEL, device="cpu")
    settings.EMBEDDING_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    model.save(str(settings.EMBEDDING_MODEL_DIR))
    check = SentenceTransformer(str(settings.EMBEDDING_MODEL_DIR), device="cpu", local_files_only=True)
    print("Bundled and verified offline load:", settings.EMBEDDING_MODEL_DIR, check.encode(["ok"]).shape)


if __name__ == "__main__":
    main()
