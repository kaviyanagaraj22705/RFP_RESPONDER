# SAP RFP Responder - Customer-Specific SAP Solution Drafting
IT Resonance intern hackathon prototype. Team: N. Kaviyasri, A. P. Vasupradaa.

Reads an RFP -> extracts requirements -> compliance matrix -> local **ITRShift / ITRTransform fit** assessment -> human accept/edit/reject -> feedback-guided second run -> approved Word pack.
(The SAP integration-architecture and ECC-to-S/4HANA migration drafting sections were removed by request; only the offering-fit assessment remains.)

## Run
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts\generate_mock_data.py     # synthetic demo data (already generated)
.venv\Scripts\streamlit run app.py
.venv\Scripts\python -m pytest                          # all tests
```
Default mode is **offline/deterministic** (no external call). To use an external LLM for MOCK/PUBLIC content only, copy `.env.example`
to `.env`, set `LLM_ENABLED=true` and `LLM_API_KEY`. The first start downloads the public `all-MiniLM-L6-v2` model weights (no documents are sent).

## Security model (read before adding real ITR documents)
* Classifications: `CONFIDENTIAL_INTERNAL`, `PUBLIC`, `MOCK`, `APPROVED_SANITIZED`, `UNKNOWN` (= confidential, default-deny).
* **One LLM gateway** (`modules/llm_gateway.py`): only MOCK / PUBLIC / APPROVED_SANITIZED content may leave; every item must carry classification
  metadata; confidential, unknown and embedding-derived chunks are blocked; outgoing text is also checked against hashed fingerprints of registered
  confidential documents, so mislabelled content is still caught. Private-LLM mode is a disabled config flag and does not bypass this.
* ITR documents: PyMuPDF, local chunking, local embeddings (sentence-transformers), local FAISS, SQLite - stored under `private_data/`
  (git-ignored, restricted to your Windows user via icacls). The database holds metadata only - never passage text.
* Offering fit is deterministic and local. Evidence passages appear only on the Offering Fit / Knowledge pages when **Authorized local reviewer** is on.
* Logs (`storage/logs/audit.log`) are allow-list metadata only; keys are redacted. Exports are scanned for confidential fingerprints and blocked on a match.
* Not guaranteed by code: encryption at rest. Use **BitLocker** or approved disk encryption. Deleting a document here does **not** remove backups,
  Git history, or cloud-synced copies.

## AI-assisted feedback loop (OpenRouter, guarded)
1. In **Human review**, besides your private reason (kept local), write an optional **general guidance** line in your own words and tick the confirmation.
2. The app rejects a note that has IDs/links/keys, is over 400 characters, or repeats 5+ consecutive words from any confidential document
   (checked again every time it is used, and again by the gateway's fingerprint scan).
3. Enable in `.env`: `LLM_ENABLED=true`, `AI_FEEDBACK_ENABLED=true`, `LLM_API_KEY=...` (never commit it). Restart.
4. On **Feedback history** you can see *exactly* what would be sent, and test it. Only `APPROVED_SANITIZED` lines go to the model.
5. The model returns consolidated rules and behaviour flags (`cautious_fit`, `show_missing_evidence`, `require_corroboration`); anything else is dropped.
   Invalid, blocked or claim-making output falls back to rule-based guidance. The fit analysis itself always runs locally.
6. In your OpenRouter account also: disable prompt logging/training, prefer zero-retention providers, set a spend limit and model allowlist.

## Production checklist
* **Embedding model:** run `python scripts/download_embedding_model.py` once (internet needed), ship the `models/` folder with the app, and set
  `EMBEDDING_OFFLINE=true` on servers without internet. There is no silent fallback: if the model cannot load the app stops with a clear message.
  Indexes record their embedder; a mismatch is refused and must be rebuilt.
* **Hosted Hugging Face embeddings (optional):** `HF_EMBEDDING_ENABLED=true` + `HF_API_TOKEN` affects the PUBLIC/MOCK store only. Confidential ITR text is always embedded
  locally. The endpoint URL in `config/settings.py` is configurable and has not been tested against the live service - verify it before relying on it.
* **Accounts:** `AUTH_REQUIRED=true`, then `python scripts/create_user.py <name> <viewer|reviewer|admin>` (hidden password prompt, min 10 chars, scrypt hashes, 5-minute lockout after 5 failures).
  viewer = read-only, reviewer = confidential evidence + review decisions, admin = Document security.
* **Database encryption:** set `DB_ENCRYPTION_KEY` (kept outside the repo). An existing plain database is converted automatically on first start. Lose the key = lose the data.
* **Folder protection:** applied at every start (Windows icacls by SID, macOS/Linux chmod 700) to `private_data/` and `storage/`. Still use full-disk encryption (BitLocker / LUKS / FileVault).
* **Exports:** Word and PDF packs (same guards). Single-instance Streamlit app: for many concurrent users put it behind your company's reverse proxy / SSO.

## Adding the real ITR documents (do this yourself, outside any AI coding session)
1. Start the app -> **Document security** -> upload the file, choose category (ITRShift / ITRTransform), Register, Process.
2. Optionally fill the expected schema (only validated facts) in the same page.
3. Never paste their contents into Claude or any chat. Do not commit `private_data/`.

## 5-minute demo
1. Dashboard: show security status. 2. **New RFP** -> sample ABC RFP -> *Analyze* (no feedback). 3. **Requirement analysis**: 40 requirements, filter Unclear.
4. **Offering fit** (toggle authorized reviewer): statuses, evidence location, evidence viewer (local only).
5. **Human review**: accept / edit / reject the fit assessment with a reason.
6. **New RFP** -> tick *Apply feedback* -> Analyze (run 2: stricter fit statuses). **Evaluation**: compare run 1 vs run 2.
7. **Final response pack**: download the Word or PDF pack. 8. **Document security**: LLM-blocked status and delete action.

## Limits (honest)
* Requirement extraction/clarity rules are heuristics tuned on the synthetic RFP; reported accuracy applies to that sample only.
* Public SAP reference texts are paraphrased summaries; each is marked `NEEDS_MANUAL_VERIFICATION` in `data/mock_sap_references/sources.json` - verify against the cited SAP pages before any external use.
* "Improvement" between runs is measured by rule checks derived from reviewer feedback and by recorded edit sizes - not by claimed fine-tuning.
* 'Fewer edits on run 2' is concluded only from real reviews of both runs by different reviewers (Evaluation page); rule checks are a labelled proxy.
* Time savings are shown only after a consultant records manual drafting time.
