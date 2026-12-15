---
status: complete
---

# Stock access by email

Commit `b40b6d52` opens sign-in and assigns stock access to members
of the existing email list. Each access check rereads the file. The API
protects quotes, search, charts and new orders across curated and catalog
stocks. Non-stock assets and private ledger records remain accessible.
Mixed daily values that include stock exposure are withheld after revocation.
Dividends still post for eligible open portfolios with previously owned shares.

The full frontend suite passed 1,542 tests. Build, ESLint, Ruff and mypy passed.
The focused backend run passed 93 tests, and an 18-test follow-up verified the
daily-value regression and the affected stock and chart APIs. Chromium rendered
both Market variants and refused an unlisted direct stock route using synthetic
data. The listed Markets screenshot matched the release README image.
