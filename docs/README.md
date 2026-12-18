# QuizMaster Documentation Index

This index separates the application documentation from the BBAT104 review
evidence. It lists only files currently tracked in the repository; it does not
claim that a document, measurement, or spreadsheet exists when it does not.

## Application documentation

| Deliverable | Location | Notes |
| --- | --- | --- |
| Software requirements specification | [SRS](SRS.md) | Functional and non-functional requirements. |
| System architecture | [System architecture](SYSTEM_ARCHITECTURE.md) | Flask, SQLite, portal boundaries, and data flow. |
| User manual | [User manual](USER_MANUAL.md) | Operational guidance for the application. |
| SIPOC process map | [SIPOC](SIPOC.md) | Assessment workflow inputs and outputs. |
| CTQ tree | [CTQ tree](CTQ_TREE.md) | Quality-critical requirements. |
| FMEA and RPN matrix | [FMEA](FMEA.md) | Risk analysis and proposed mitigations. |
| Defect log and checksheet | [Defect log](DEFECT_LOG.md) | Development/test defect records and Pareto summary. |
| PDCA cycle log | [PDCA log](PDCA_LOG.md) | Continuous-improvement record. |
| Test report | [Test report](../TEST_REPORT.md) | Commands and observed verification results. |

## BBAT104 College Review 3 & 4 evidence pack

The [college review index](college_review/README.md) links the targeted
evidence set: requirements traceability, role/permission matrix, database
design, API documentation, module inventory, stakeholder/voice/CTQ analysis,
FMEA and House-of-Quality method, SIPOC/Fishbone/Pareto analysis, test cases,
and the final verification record.

The repository also tracks rendered [Pareto](../static/images/pareto_chart.png)
and [Fishbone](../static/images/fishbone_diagram.png) figures. The available
workbook preview is kept under
[`college_review/workbooks`](college_review/workbooks/); it is a preview, not a
substitute for a completed editable workbook.

## Known evidence gaps

- No dedicated standalone architecture-flowchart artifact was found; the
  architecture is documented in Markdown rather than represented as a separate
  diagram file.
- No completed editable Excel workbook for the stakeholder or House-of-Quality
  analysis is tracked. The prior spreadsheet-export runtime limitation is
  recorded in the college review final verification report and `TEST_REPORT.md`.
- No authenticated application screenshot set is tracked. Any future public
  screenshots must use synthetic data and must not reveal answer keys, user
  records, or source examination papers.
