# Security Policy

## Supported scope

QuizMaster is a course project. The public repository contains source code and
documentation, not a hosted production service. There is no public security
support SLA or managed deployment associated with this repository.

## Reporting a vulnerability

Do not open a public GitHub issue for a suspected vulnerability and do not
include passwords, session cookies, API keys, student data, teacher data,
uploaded examination papers, or database files in a report. Contact the
project owner through the private course communication channel, with:

- a concise description of the impact;
- reproduction steps using synthetic data only;
- the affected route or component; and
- any suggested mitigation.

The project owner will confirm receipt and decide whether a private fix is
needed before any public discussion. No response or remediation timeframe is
promised for this academic project.

## Local deployment responsibilities

Anyone running a local or hosted copy is responsible for supplying a unique
`SECRET_KEY`, protecting bootstrap credentials, keeping `quiz.db` and uploads
outside version control, applying dependency updates, and restricting access to
student submissions and Smart Import source papers. Use the tracked
[`.env.example`](.env.example) only as a name-and-placeholder reference; it
does not contain deployable credentials and is not loaded automatically.
