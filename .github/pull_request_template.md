## Summary

Describe the focused change and its user-visible outcome.

## Verification

- [ ] I ran the relevant pytest coverage.
- [ ] I verified the affected authorized role(s) and route(s).
- [ ] I updated `TEST_REPORT.md` for a repair or milestone where appropriate.

## Data and security

- [ ] This change contains no passwords, keys, tokens, database files,
      uploaded papers, submissions, or personal data.
- [ ] Any database change is idempotent and backwards-compatible.
- [ ] Authorization is enforced server-side in the relevant route and service.

## Scope

- [ ] The Admin, Teacher, and Student portal boundary is preserved.
- [ ] This pull request does not add hosting, billing, organization switching,
      or a fourth portal.
