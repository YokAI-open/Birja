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

## Release CI follow-up

PR #89 on `92875e37` exposed an outdated pin in the recovery source profiles.
The correction binds the current dividend activation source while retaining
both prior schema `0034` profiles. The latest candidate and serving predecessor
both passed exact source checks. Local image and recovery verification passed,
including 131 CI contracts, 22 recovery contract tests and the real PostgreSQL
stock recovery suite against disposable databases. CI must rerun on the
corrected commit.

GitHub's next run passed the image job and the offline operational checks.
One frontend test inspected the portfolio editor before its asynchronous
query notification reached the observer. The test now waits for both the
cleared draft and the saved state. All 1,542 frontend tests passed locally
with coverage and the type check passed. The application code is identical
to the preceding PR commit.

The browser report for the preceding run identified five failures. The
isolated metal fixture now forwards stock visibility into the real daily-value
API. The stock widget test accepts the initial crypto history request while
permissions load and still refuses internal history queries for the selected
stock workspace. All five affected Playwright scenarios passed on a fresh
Docker test stack. The application code is identical to the preceding commit.

On `91bdf36c`, the hosted frontend, image, browser and recovery jobs passed.
The backend run passed 2,784 tests before the OpenAPI route inventory rejected
the new authenticated stock-access read. The inventory now explicitly lists
that endpoint. The 62 focused route, registration and stock-access tests
passed against isolated PostgreSQL and Redis. The runtime source is unchanged.
