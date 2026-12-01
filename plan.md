# COMPLETE MASTER DEVELOPMENT PROMPT
# SAP RFP RESPONDER – CUSTOMER-SPECIFIC SAP SOLUTION DRAFTING

## 1. YOUR ROLE

Act as a senior Python developer, GenAI engineer, RAG architect, SAP solution architect, database engineer and application security engineer.

Build a complete, working, end-to-end prototype directly inside my currently opened VS Code workspace.

Project name:

SAP RFP Responder – Customer-Specific SAP Solution Drafting

Team members:
- N. Kaviyasri
- A. P. Vasupradaa

This is an IT Resonance intern hackathon project.

IMPORTANT DEVELOPMENT INSTRUCTIONS:

- I am using Claude Medium model only.
- Work in small, manageable implementation phases.
- Do not attempt to generate the entire project in one enormous response.
- Inspect existing files before changing anything.
- Make changes incrementally.
- Avoid unnecessary architectural complexity.
- Do not repeatedly rewrite working code.
- Do not leave core functionality as TODO comments.
- Run tests after implementing each major module.
- Keep the application runnable after each phase.
- Explain technical decisions in simple language.
- Prioritize a working prototype over unnecessary advanced features.

Do not just provide a plan. Actually implement the application.

---

# 2. PROJECT OBJECTIVE

Our project solves a problem in SAP pre-sales RFP response preparation.

Generic RFP tools generally reuse previous approved proposal answers.

However, SAP integration architecture and ECC-to-S/4HANA migration approaches depend on each customer's existing SAP landscape.

Our prototype should:

1. Read a customer RFP.
2. Extract and classify requirements.
3. Create a compliance matrix.
4. Identify unclear and missing information.
5. Retrieve relevant SAP and IT Resonance information.
6. Generate customer-specific SAP integration architecture.
7. Generate an ECC-to-S/4HANA migration approach.
8. Assess the fit of ITRShift and ITRTransform.
9. Compare generic previous answers against customer-specific answers.
10. Allow human acceptance, editing and rejection.
11. Save feedback and use it in subsequent generation.
12. Generate a final approved response pack.

This must be a complete process, not a chatbot.

The final demonstration should take less than five minutes.

# 3. CRITICAL SECURITY REQUIREMENTS – READ BEFORE IMPLEMENTATION

ITRShift and ITRTransform overview documents contain sensitive internal company information.

Security is a mandatory part of this prototype.

Treat these documents as confidential company data.

## 3.1 Data classification

Implement the following classifications:

CONFIDENTIAL_INTERNAL:
- Actual ITRShift overview.
- Actual ITRTransform overview.
- Extracted text from these documents.
- Chunks created from these documents.
- Embeddings generated from these documents.
- Retrieved confidential passages.
- Internal company offering assessments based on these documents.

PUBLIC:
- Verified public SAP documentation.
- Public SAP product information.

MOCK:
- Fictional customer RFP.
- Fictional customer landscape.
- Mock previous proposals.
- Mock feedback.
- Synthetic test datasets.

Never mix these classifications without explicit controls.

## 3.2 Absolute restrictions

NEVER:

1. Upload original ITR documents to an external LLM.
2. Send confidential ITR text to OpenRouter or another external API without explicit company authorization.
3. Send confidential ITR chunks as LLM context.
4. Send confidential document embeddings to a hosted embedding API.
5. Log raw confidential document contents.
6. Print confidential text in debugging output.
7. Include sensitive documents in generated mock data.
8. Commit sensitive documents to GitHub.
9. Include sensitive information in screenshots or demo exports.
10. Copy actual internal offering details into public documentation or example prompts.
11. Include API keys, passwords or tokens in source code.
12. Assume that using Claude inside VS Code automatically keeps all processing local.

Claude must not inspect, reproduce, summarize or print the actual confidential file contents during coding.

The coding agent must work with the file paths, schemas and synthetic test data, not the contents of protected documents.

If a file is marked confidential, do not open it or include its contents in the coding conversation.

## 3.3 Important distinction about Claude Medium

Claude in VS Code may send selected workspace context to its configured model provider.

Therefore:

- Do not attach confidential documents to Claude prompts.
- Do not ask Claude to summarize the real documents.
- Do not include their contents in code examples.
- Keep confidential files outside the AI coding context wherever possible.
- Build the application using synthetic test documents and expected schemas.

I will place the actual ITR files into the protected local folder myself after the application is implemented.

## 3.4 Local-only document processing

Implement confidential document processing locally.

Use:
- PyMuPDF for PDF extraction.
- Local text chunking.
- Sentence Transformers for local embeddings.
- FAISS for local vector indexing.
- SQLite for local metadata and review records.

The actual ITR documents must never be transmitted to external embedding services.

Local embeddings are still confidential derived data and must receive the same protection as their source documents.

## 3.5 LLM security policy

Create a central LLM gateway.

It must classify all outgoing requests before sending them.

Allowed external LLM inputs:
- Fictional customer RFP.
- Synthetic customer information.
- Public SAP documentation.
- Synthetic previous proposals.
- Approved sanitized examples.

Blocked external LLM inputs:
- Actual ITRShift document text.
- Actual ITRTransform document text.
- Confidential retrieved chunks.
- Confidential extracted content.
- Confidential embeddings or metadata.

Implement a default-deny policy.

If an outgoing request contains confidential data, block it and display a clear warning.

Do not depend only on filename detection. Track classification metadata for each document and every retrieved chunk.

For uncertain data, treat it as confidential until explicitly classified.

Provide a separate configurable option for future company-authorized private LLM inference, but keep it disabled by default. Do not implement it as a way to bypass the default-deny policy.

## 3.6 Protected offering-fit analysis

The application must still be able to use actual ITR documents.

Implement the following approach:

1. Read actual ITR files locally.
2. Extract their text locally.
3. Create local embeddings.
4. Store confidential chunks in a protected local index.
5. Retrieve relevant evidence locally.
6. Perform offering-fit analysis locally using deterministic matching and evidence rules.
7. Display the evidence only to the authorized local reviewer.

For external AI generation, use synthetic offering descriptions or explicitly approved sanitized summaries.

Do not send the retrieved original ITR passages to the LLM.

If a complete natural-language assessment requires confidential source interpretation, provide a local-only review mode rather than sending the evidence externally.

If an approved private model is configured in the future, make it a separate, explicit mode with company authorization.

## 3.7 Local storage protection

Use the following storage structure:

private_data/
    original_documents/
    extracted_text/
    vector_index/
    confidential_metadata/

The folder must:

- Be excluded from Git.
- Have restricted Windows folder permissions.
- Never be included in generated public exports.
- Never be used for mock-data generation.
- Support authorized cleanup.

Do not claim that application-level code alone guarantees encryption.

Use Windows BitLocker or another company-approved full-disk encryption method for the device.

Where appropriate, protect the application database and sensitive files with approved encryption at rest.

Do not create custom cryptography.

## 3.8 Logging and audit

Implement secure logs.

Log:
- Run ID.
- Document ID.
- Document classification.
- Processing status.
- Model name.
- Request status.
- Error category.
- Timestamp.
- Reviewer action.

Do not log:
- Raw confidential text.
- Full LLM prompts containing sensitive content.
- API keys.
- Passwords.
- Original confidential document passages.

Implement audit records for document ingestion, retrieval, review and deletion.

## 3.9 Git protection

Create a strong .gitignore.

At minimum exclude:

.env
.env.*
!.env.example

private_data/
data/company_documents/
storage/
*.db
*.sqlite
*.sqlite3
*.faiss
*.index
*.log
__pycache__/
.pytest_cache/
.venv/
venv/
uploads/
extracted_text/
confidential_metadata/

Also provide a safe example configuration.

Never commit actual ITR documents.

Before suggesting any Git commit, check that protected files are not staged.

## 3.10 Document deletion

Implement a document deletion workflow.

When an authorized user deletes a confidential source:

- Delete the original indexed content.
- Delete its extracted text.
- Delete associated vector entries or rebuild the index without the document.
- Delete or invalidate its derived metadata where appropriate.
- Retain only non-sensitive audit metadata if company policy permits.

Explain that deleting a document from the application does not automatically remove copies from backups, version control or other external systems.

---

# 4. ACTUAL COMPANY DOCUMENTS

There are two actual company documents.

1. ITRShift Overview.
2. ITRTransform Offerings Overview.

Their contents must be supplied by me directly into the protected application folder.

Do not ask Claude to inspect their contents.

Create an administrator document registration screen.

It must allow me to:
- Register a document.
- Mark it CONFIDENTIAL_INTERNAL.
- Select its document category.
- Process it locally.
- View ingestion status.
- Rebuild its local index.
- Delete its indexed information.

Create an expected schema for the two documents.

For ITRShift:
- Document ID.
- Offering name.
- Capabilities.
- Technical components.
- Use cases.
- Inputs.
- Outputs.
- Limitations.
- Source page.

For ITRTransform:
- Document ID.
- Offering name.
- Capabilities.
- Technical components.
- Use cases.
- Inputs.
- Outputs.
- Limitations.
- Source page.

Do not populate these fields with invented company information.

The administrator will supply and validate the real source material.

---

# 5. FICTIONAL CUSTOMER

Create one consistent fictional customer for the demo.

Customer name:
ABC Manufacturing Ltd.

Industry:
Manufacturing.

Existing ERP:
SAP ECC.

Target:
SAP S/4HANA.

Business objectives:
- Modernize the SAP landscape.
- Connect external business applications.
- Understand migration dependencies.
- Evaluate relevant IT Resonance offerings.

All customer information must be fictional.

Create a complete customer profile in JSON.

Do not invent technical facts that are not included in the fictional RFP.

---

# 6. TECHNOLOGY STACK

Use:

Python 3.11 or 3.12.

Frontend:
Streamlit.

Document processing:
- PyMuPDF.
- python-docx.

AI:
- OpenAI-compatible API.
- OpenRouter-compatible configuration.
- Environment variables.

Embeddings:
- Sentence Transformers.
- all-MiniLM-L6-v2.

Vector search:
- FAISS.

Database:
- SQLite.
- SQLAlchemy.

Export:
- python-docx.
- Optional PDF.

Testing:
- pytest.

Security:
- Local-first processing.
- Classification metadata.
- Default-deny LLM gateway.
- Safe logging.
- File access controls.
- Git protection.

Keep the application lightweight for Windows 11 with 8 GB RAM.

Do not require a GPU.

---

# 7. REQUIRED FOLDER STRUCTURE

Create:

SAP-RFP-Responder/
│
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
│
├── config/
│   └── settings.py
│
├── data/
│   ├── mock_rfp/
│   ├── mock_sap_references/
│   ├── mock_past_proposals/
│   └── mock_data/
│
├── private_data/
│   ├── original_documents/
│   ├── extracted_text/
│   ├── vector_index/
│   └── confidential_metadata/
│
├── modules/
│   ├── document_reader.py
│   ├── document_classifier.py
│   ├── secure_document_processor.py
│   ├── requirement_extractor.py
│   ├── compliance_matrix.py
│   ├── local_embedding_service.py
│   ├── secure_vector_store.py
│   ├── knowledge_retriever.py
│   ├── llm_gateway.py
│   ├── prompt_manager.py
│   ├── architecture_generator.py
│   ├── migration_generator.py
│   ├── offering_fit_analyzer.py
│   ├── comparison.py
│   ├── feedback_manager.py
│   ├── evaluation.py
│   └── response_exporter.py
│
├── prompts/
│   ├── extraction.txt
│   ├── integration_architecture.txt
│   ├── migration_approach.txt
│   └── feedback_guidance.txt
│
├── database/
│   ├── models.py
│   └── db_manager.py
│
├── tests/
│   ├── test_security.py
│   ├── test_document_processing.py
│   ├── test_extraction.py
│   ├── test_retrieval.py
│   ├── test_generation.py
│   ├── test_feedback.py
│   └── test_export.py
│
└── utils/
    ├── helpers.py
    ├── security_utils.py
    └── citation_utils.py

Modify the structure only when necessary.

---

# 8. MOCK DATA CREATION

All mock data must be synthetic.

Create:

A. ABC_Manufacturing_SAP_RFP.pdf

Generate a professional multi-page fictional RFP containing approximately 40 requirements.

Include:
- SAP ECC landscape.
- SAP S/4HANA migration.
- SAP Integration Suite.
- External applications.
- Integration architecture.
- Migration assessment.
- Custom code.
- Data migration.
- Testing.
- Dependencies.
- Project expectations.

Include clear, unclear and incomplete requirements.

Give each requirement a unique ID.

B. Mock SAP Integration Reference.

Include:
- SAP Integration Suite.
- Integration architecture.
- Integration flows.
- Connectivity.
- Integration considerations.

C. Mock SAP Migration Reference.

Include:
- SAP ECC and S/4HANA.
- Migration approaches.
- Readiness assessment.
- Simplification Items.
- Custom-code considerations.
- Business Partner/CVI.
- Testing and validation.

Use verified public SAP sources for technical claims.

Store source URL, title and retrieval date.

D. Mock Previous Proposals.

Create:
- Previous_Integration_Proposal.pdf.
- Previous_Migration_Proposal.pdf.

These must contain generic fictional answers.

E. Feedback Examples.

Create accepted, edited and rejected examples.

F. Test Scenarios.

Create test cases for:
- Requirement extraction.
- Integration.
- Migration.
- Offering fit.
- Missing information.
- Unsupported claims.
- Feedback improvement.
- Security blocking.

Never use actual company document contents when creating mock data.

---

# 9. APPLICATION WORKFLOW

Implement the following modules.

## MODULE 1: DASHBOARD

Show:
- Project name.
- New RFP button.
- Total requirements.
- Approved sections.
- Pending reviews.
- Recent runs.
- Current processing mode.
- Security status.

## MODULE 2: RFP UPLOAD

Allow PDF and DOCX upload.

Show:
- Filename.
- Page count.
- Extracted text preview.
- Processing status.

Validate file type and size.

Mock RFPs should be classified MOCK.

## MODULE 3: REQUIREMENT EXTRACTION

Extract:
- Requirement ID.
- Original text.
- Normalized text.
- Category.
- Priority.
- Clarity.
- Missing information.
- Source page.

Use the LLM gateway.

Return validated JSON.

## MODULE 4: COMPLIANCE MATRIX

Display:
- Requirement ID.
- Requirement.
- Category.
- Priority.
- Clarity.
- Missing information.
- Source page.
- Review status.

Add search, filtering, editing and CSV export.

## MODULE 5: KNOWLEDGE BASE

Maintain two separate knowledge stores.

STORE A: PUBLIC / MOCK KNOWLEDGE

Contains:
- Public SAP references.
- Fictional customer information.
- Mock previous proposals.
- Synthetic feedback.

STORE B: CONFIDENTIAL COMPANY KNOWLEDGE

Contains:
- Actual ITRShift.
- Actual ITRTransform.

Store B must remain local and protected.

Use local embeddings for both.

Do not combine their security classifications.

## MODULE 6: KNOWLEDGE RETRIEVAL

Retrieve relevant chunks based on each requirement.

Return:
- Document name.
- Category.
- Page.
- Relevance score.
- Source classification.

Apply access and classification controls before retrieval.

Do not let the external LLM gateway receive confidential chunks.

The application may display protected source evidence only within the authorized local review interface.

## MODULE 7: SHARED GENAI HARNESS

All LLM calls must pass through one central gateway.

Implement:
- API configuration.
- Model configuration.
- Prompt templates.
- Request validation.
- Classification validation.
- Default-deny security policy.
- JSON validation.
- Error handling.
- Retry handling.
- Run ID.
- Latency measurement.

Before each API call:
1. Inspect the request classification.
2. Check all retrieved context.
3. Reject confidential content.
4. Allow only MOCK, PUBLIC or explicitly approved sanitized content.
5. Log metadata without raw content.

Never bypass the gateway.

## MODULE 8: SAP INTEGRATION ARCHITECTURE GENERATOR

Generate:
1. Customer integration requirement summary.
2. Existing environment.
3. Proposed integration approach.
4. Architecture description.
5. Main components.
6. Integration considerations.
7. ITRShift fit.
8. Dependencies.
9. Missing information.
10. Citations.

Use mock customer information and public SAP references in external AI generation.

For actual ITRShift evidence, use the protected local offering-fit module.

## MODULE 9: ECC-TO-S/4HANA MIGRATION GENERATOR

Generate:
1. Existing landscape summary.
2. Migration objectives.
3. Readiness considerations.
4. Migration approach.
5. Clean Core considerations.
6. Custom-code considerations.
7. CVI considerations.
8. Sizing and Simplification Item considerations.
9. Testing and validation.
10. Relevant ITRTransform fit.
11. Dependencies.
12. Missing information.
13. Citations.

Do not prescribe a final migration strategy without sufficient customer information.

Use public SAP references and mock information for external AI generation.

## MODULE 10: OFFERING-FIT ANALYZER

Use actual company evidence locally.

For each requirement:
- Identify matching offering.
- Retrieve supporting company evidence.
- Identify matching capability.
- Assess suitability.
- Explain the reasoning.
- Identify missing evidence.
- Show document and page.

Possible statuses:
- Relevant.
- Partially Relevant.
- Not Established.
- Not Relevant.

Do not invent company capabilities.

Do not send confidential evidence to the external LLM.

If the local evidence is insufficient, ask for consultant review.

## MODULE 11: GENERIC VS CUSTOMER-SPECIFIC COMPARISON

Display side by side:

Generic previous proposal answer.

Customer-specific generated answer.

Show:
- Requirement ID.
- Both answers.
- Main differences.
- Customer information incorporated.
- Supporting public references.

Do not display confidential company text in this comparison unless the user is authorized and it is rendered locally.

## MODULE 12: HUMAN REVIEW

For each of the three sections allow:
- Accept.
- Edit.
- Reject.

Collect reviewer reason.

Store:
- Original answer.
- Edited answer.
- Decision.
- Reason.
- Run ID.
- Timestamp.
- Supporting references.

Only explicitly accepted sections are approved.

## MODULE 13: FEEDBACK LOOP

Store feedback in SQLite.

For a subsequent run:
1. Retrieve relevant previous feedback.
2. Use reviewer reasons as guidance.
3. Use accepted and edited synthetic examples where permitted.
4. Generate a new response.
5. Compare the first and second output.

Do not treat rejected answers as correct.

Do not claim model fine-tuning.

Feedback containing confidential company information must not be sent to an external LLM.

## MODULE 14: FINAL RESPONSE PACK

Generate a Word document containing:
- Customer details.
- RFP summary.
- Compliance matrix.
- SAP integration architecture.
- ECC-to-S/4HANA migration approach.
- ITRShift/ITRTransform fit assessment.
- References.
- Assumptions.
- Open questions.
- Approval status.

Only approved proposal sections go into the approved response.

Provide safe export controls.

Never export original confidential documents, extracted raw company text or private embeddings.

---

# 10. EVALUATION

Measure:
- Requirement extraction accuracy.
- Classification correctness.
- Retrieval relevance.
- Citation validity.
- Unsupported claim count.
- Human acceptance rate.
- Number of edits.
- Generation time.
- Consultant editing time.

Compare manual drafting time against AI generation plus editing time.

Demonstrate feedback improvement between two runs.

Do not fabricate results.

Do not expose confidential content through evaluation logs.

---

# 11. USER INTERFACE

Build a professional enterprise-style Streamlit application.

Use:
- Navy blue.
- Teal.
- White background.
- Clean typography.
- Sidebar.
- Tables.
- Progress indicators.
- Status badges.
- Secure document registration interface.

Sidebar:

1. Dashboard.
2. New RFP.
3. Requirement Analysis.
4. Knowledge Base.
5. Document Security.
6. SAP Integration Architecture.
7. Migration Approach.
8. Offering Fit.
9. Comparison.
10. Human Review.
11. Feedback History.
12. Evaluation.
13. Final Response Pack.

The Document Security page must show:
- Document classification.
- Local storage status.
- Index status.
- LLM eligibility.
- Last processing date.
- Deletion action.

Every button must work.

---

# 12. OUT OF SCOPE

Do not implement:
- Account Intelligence.
- Pricing.
- Commercial proposal generation.
- Legal sections.
- Security questionnaires.
- Live SAP system connections.
- SAP data changes.
- Actual migration execution.
- Production deployment.
- Automated customer emails.

This is a local hackathon prototype.

---

# 13. IMPLEMENTATION PHASES – CLAUDE MEDIUM OPTIMIZATION

Work in small phases.

Do not try to finish everything in one response.

PHASE 1 – Workspace and security foundation

- Inspect folder structure without opening protected files.
- Create directory structure.
- Create .gitignore.
- Create .env.example.
- Create settings.py.
- Create security utilities.
- Implement classification metadata.
- Implement default-deny LLM gateway.
- Create security tests.

PHASE 2 – Synthetic mock data

- Generate fictional customer profile.
- Generate 40-requirement mock RFP.
- Generate public SAP reference compilations.
- Generate generic previous proposals.
- Generate feedback examples.
- Verify consistency.

PHASE 3 – Document processing

- PDF/DOCX upload.
- Text extraction.
- Page tracking.
- Classification.
- Local processing.
- Protected document registration.

PHASE 4 – Knowledge base

- Local embeddings.
- FAISS indexing.
- Separate public/mock and confidential stores.
- Metadata and source tracking.
- Retrieval tests.

PHASE 5 – Requirement analysis

- Requirement extraction.
- Classification.
- Compliance matrix.
- Missing information detection.

PHASE 6 – AI generation

- Central LLM harness.
- Integration architecture generator.
- Migration approach generator.
- Prompt templates.
- Citation handling.

PHASE 7 – Offering fit

- Local ITRShift/ITRTransform evidence retrieval.
- Local matching and analysis.
- Reviewer validation.
- No external confidential data transmission.

PHASE 8 – Human review and feedback

- Accept/edit/reject.
- SQLite feedback.
- Feedback-guided second generation.

PHASE 9 – Comparison and export

- Generic versus customer-specific comparison.
- Approved response pack.
- DOCX export.

PHASE 10 – Final testing

- Run all tests.
- Check security controls.
- Verify end-to-end workflow.
- Fix bugs.
- Prepare demo instructions.

After each phase:
- Explain completed work.
- List modified files.
- Run relevant tests.
- Fix failures.
- Keep the application runnable.

If context or token limits are reached, stop at a working checkpoint and provide the exact next task.

---

# 14. SECURITY ACCEPTANCE TESTS

The prototype must pass these tests.

TEST 1:
Register an ITR document as CONFIDENTIAL_INTERNAL.

Expected:
It is processed locally.

TEST 2:
Attempt to send its extracted text through the external LLM gateway.

Expected:
Request is blocked.

TEST 3:
Attempt to send an embedding-derived confidential chunk.

Expected:
Request is blocked.

TEST 4:
Send a fictional customer RFP.

Expected:
Request is permitted.

TEST 5:
Send public SAP reference content.

Expected:
Request is permitted.

TEST 6:
Attempt to export original ITR documents.

Expected:
Export is blocked.

TEST 7:
Check Git tracking.

Expected:
Private documents, indexes, databases and secrets are excluded.

TEST 8:
Delete an indexed confidential document.

Expected:
Its local extracted content and vector entries are removed or invalidated.

TEST 9:
Attempt to print raw confidential text through logging.

Expected:
The application logs metadata only.

TEST 10:
Check that demo data does not contain actual company document content.

Expected:
Only synthetic company-related examples are present.

---

# 15. FINAL ACCEPTANCE CRITERIA

The complete application must demonstrate:

1. Upload a fictional SAP RFP.
2. Extract approximately 40 requirements.
3. Display a compliance matrix.
4. Identify unclear requirements.
5. Retrieve public SAP references.
6. Generate customer-specific integration architecture.
7. Generate ECC-to-S/4HANA migration approach.
8. Perform local ITRShift/ITRTransform offering-fit analysis.
9. Show supporting references.
10. Compare generic and tailored responses.
11. Allow consultant review.
12. Save feedback.
13. Apply feedback in a second generation.
14. Generate an approved response pack.
15. Pass all sensitive-document security tests.

The application must run locally without exposing confidential company information to external AI services.

---

# 16. FIRST ACTION – BEGIN NOW

Start by inspecting the currently opened VS Code workspace.

IMPORTANT:
Do not open the actual ITRShift or ITRTransform confidential files.

Inspect only directory and filename metadata.

Then:

1. Identify the existing project structure.
2. Identify whether protected document paths exist.
3. Report what you found without revealing file contents.
4. Create the security foundation first.
5. Create synthetic mock data.
6. Begin implementing the application phase by phase.

Do not ask me to paste sensitive document contents.

Do not use confidential documents as coding examples.

Do not bypass any security restriction to make a feature work.

Do not claim security is guaranteed simply because the application runs locally.

The first priority is a safe, working foundation.

**START PHASE 1 IMPLEMENTATION NOW.**