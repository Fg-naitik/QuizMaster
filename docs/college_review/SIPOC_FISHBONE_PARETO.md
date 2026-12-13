# SIPOC, Fishbone, and Pareto Analysis

## SIPOC — examination delivery

| Suppliers | Inputs | Process | Outputs | Customers |
| --- | --- | --- | --- | --- |
| Teachers, Admins | Authorized quiz, questions, schedule, rules | Author → assign → deliver → save → grade → publish | Attempts, results, reports, feedback | Students, Teachers, Admins |

## Fishbone starting categories

The repository includes root-cause diagram artifacts for review. Use the following investigation categories when an observed issue is recorded: People (authoring/training), Process (review/approval), Technology (browser/network/database), Data (question/marks/mapping), Policy (authorization/schedule), and Measurement (missing telemetry). These are investigation prompts, not a claim that each category caused a defect.

## Pareto boundary

The Quality & Reliability Issue Distribution route excludes legacy templates and proposed records. It calculates category frequencies and cumulative share only from `record_origin = 'observed'`. At audit time, no observed records were present; the empty state is therefore the correct visualization and no artificial defects were inserted.
