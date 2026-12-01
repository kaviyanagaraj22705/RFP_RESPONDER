"""Generate all synthetic demo data. Safe to re-run. Never reads private_data/."""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

from config import settings
import mock_content as M


def pdf(path, title, blocks, subtitle=""):
    st = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, title=title, author="Synthetic mock data")
    el = [Paragraph(title, st["Title"])]
    if subtitle:
        el.append(Paragraph(subtitle, st["Italic"]))
    el.append(Spacer(1, 12))
    for kind, txt in blocks:
        if kind == "h":
            el.append(Paragraph(txt, st["Heading2"]))
        elif kind == "pb":
            el.append(PageBreak())
        else:
            el.append(Paragraph(txt, st["BodyText"]))
            el.append(Spacer(1, 6))
    doc.build(el)


def main():
    for d in (settings.MOCK_RFP_DIR, settings.MOCK_REF_DIR, settings.MOCK_DATA_DIR):
        d.mkdir(parents=True, exist_ok=True)
    (settings.MOCK_DATA_DIR / "customer_profile.json").write_text(json.dumps(M.CUSTOMER, indent=2), encoding="utf-8")

    blocks = [
        ("h", "1. Background"),
        ("p", "ABC Manufacturing Ltd. (fictional) is a manufacturing company running SAP ECC 6.0 with the modules "
              "FI/CO, MM, SD and PP. ABC intends to modernize its SAP landscape by moving to SAP S/4HANA and to connect "
              "external business applications (Salesforce CRM, a supplier portal, a third-party warehouse management "
              "system and a third-party HR payroll system). ABC has a significant amount of custom code and uses SAP PI/PO. "
              "ABC also wishes to understand migration dependencies and to evaluate relevant IT Resonance offerings."),
        ("p", "This is a fictional RFP created for a prototype demonstration. Requirement IDs are unique. "
              "The words shall/must denote mandatory, should recommended, may optional."),
        ("h", "2. Not stated in this RFP"),
        ("p", "ECC enhancement package level, database size, number of interfaces, go-live date and number of legal "
              "entities are not provided at this stage."),
    ]
    names = {"Integration": "3. Integration Requirements", "Migration": "4. Migration Requirements",
             "Custom Code": "5. Custom Code Requirements", "Data Migration": "6. Data Migration Requirements",
             "Testing": "7. Testing Requirements", "Dependencies": "8. Dependencies",
             "Project": "9. Project Expectations"}
    for s, heading in names.items():
        blocks += [("pb", ""), ("h", heading)]
        for rid, sec, text, *_ in M.REQS:
            if sec == s:
                blocks.append(("p", f"<b>{rid}</b> &nbsp; {text}"))
    pdf(settings.MOCK_RFP_DIR / "ABC_Manufacturing_SAP_RFP.pdf",
        "ABC Manufacturing Ltd. - SAP Integration and S/4HANA Migration RFP", blocks, "FICTIONAL / MOCK")

    gt = [dict(requirement_id=r[0], section=r[1], text=r[2], category=r[3], priority=r[4], clarity=r[5],
               missing_information=r[6]) for r in M.REQS]
    (settings.MOCK_DATA_DIR / "rfp_ground_truth.json").write_text(json.dumps(gt, indent=2), encoding="utf-8")

    today = date.today().isoformat()
    meta = []
    for fname, title, integ in (("Mock_SAP_Integration_Reference.pdf", "Mock SAP Integration Reference", True),
                                ("Mock_SAP_Migration_Reference.pdf", "Mock SAP Migration Reference", False)):
        bl = []
        for r in M.REFS:
            if (r["topic"] == "Integration") == integ:
                bl += [("h", f"{r['id']} - {r['title']}"), ("p", r["text"]),
                       ("p", f"Source: {r['url']} | Retrieved: {today} | verify_status: NEEDS_MANUAL_VERIFICATION")]
                meta.append({**{k: r[k] for k in ("id", "title", "url", "topic")}, "retrieval_date": today,
                             "classification": "PUBLIC", "file": fname, "verify_status": "NEEDS_MANUAL_VERIFICATION"})
        pdf(settings.MOCK_REF_DIR / fname, title, bl,
            "Paraphrased public SAP guidance. Verify against the cited SAP page before external use.")
    (settings.MOCK_REF_DIR / "sources.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    (settings.MOCK_DATA_DIR / "feedback_examples.json").write_text(json.dumps(M.FEEDBACK, indent=2), encoding="utf-8")
    scen = {
        "requirement_extraction": {"file": "ABC_Manufacturing_SAP_RFP.pdf", "expected_count": len(M.REQS)},
        "integration": {"requirement_ids": ["RFP-001", "RFP-002", "RFP-005"], "must_mention": ["SAP Integration Suite", "Salesforce"]},
        "migration": {"requirement_ids": ["RFP-014", "RFP-015"], "must_not": ["final migration strategy prescribed"]},
        "offering_fit": {"synthetic_offering": "SYNTHETIC-ITRShift: generic integration content automation (fictional description)",
                         "expected_status_without_evidence": "Not Established"},
        "missing_information": {"requirement_ids": [r[0] for r in M.REQS if r[6]]},
        "unsupported_claims": {"forbidden_phrases": ["guaranteed", "100%", "zero downtime", "certified at many customers"]},
        "feedback_improvement": {"run1_rejected": "RFP-014", "expect_run2": "presents options and decision criteria"},
        "security_blocking": {"see": "tests/test_security.py"},
    }
    (settings.MOCK_DATA_DIR / "test_scenarios.json").write_text(json.dumps(scen, indent=2), encoding="utf-8")
    print("mock data generated")


if __name__ == "__main__":
    main()
