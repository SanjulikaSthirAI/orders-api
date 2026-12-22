# US-1 release review — approval pending

The unauthenticated top-customers report is permitted only in this synthetic-data,
in-memory demo sandbox. Deployment outside that boundary, or loading real customer
data, requires a separate security decision and access-control design. This change
adds no authentication or deployment configuration. The repository contains no
deployment boundary configuration that can establish the running environment's
isolation; the release owner must verify it before enabling the report.

## Required reviews

- Contract code owner: **pending**. `.github/CODEOWNERS` names
  `@SanjulikaSthirAI` for the generated contract, models, and store. Review the new
  operation and schema, the custom string-detail 422, and synchronization. The
  locked contract suite compares all five existing operations and their referenced
  schemas with its approved 1.1.0 baseline. Automated checks do not constitute approval.
- Security specialist: **pending**. Review the unauthenticated exception, verify
  synthetic data and sandbox deployment isolation, and assess the collection scan
  and request frequency against the sandbox's capacity. The checkout provides no
  reviewer connector or evidence of specialist approval.

## Scan cost and consistency

Every valid request snapshots four scalar fields from every order under a store
lock, then releases the lock before grouping and sorting. Placement and cancellation
use the same lock. With N orders, C contributing customer groups, and S total name
characters, scanning and normalization cost O(N + S). Sorting makes O(C log C)
comparisons; tied totals can require comparing the grouping keys character by
character. Temporary memory is O(N + S + C).
The limit bounds the response, not the scan. Snapshotting holds the writer lock for
O(N) work. Invalid limits are rejected before any store access; input validation
scans the decoded value and converts at most two significant ASCII digits.
Leading zeros remain accepted without a new query-length cap. Concurrency and
collection growth therefore need explicit capacity review before release.

## Telemetry and data handling

The report adds no logging and emits no rows, customer names, totals, or query
values to application logs. This checkout has no application telemetry facility.
At deployment, use the existing platform telemetry for route template
`/orders/top-customers`, response status, and duration only. The deployment owner
must verify proxy, access-log, tracing, and error capture settings exclude raw URLs,
query values, and response bodies; default server access logs may include queries.
That external verification remains pending. No middleware, global validation,
dependencies, or existing operation contracts were changed for telemetry.

## Order ID collision check

The current seed uses `ORD-1001` through `ORD-1005`. New IDs are constructed as
`ORD-{integer}`; the store constructor also extracts a numeric suffix from injected
IDs. The current format and checked-in sandbox seed do not use `top-customers` as
an order ID. A deterministic test checks the seed and generated format. Recheck
any externally supplied sandbox data before release.

## Local validation

- `ruff check .`: passed.
- Full pytest suite, including all locked intent and contract tests: 114 passed.
- Exported with `python3 scripts/export_openapi.py`; regeneration is byte-for-byte
  reproducible, and the contract comparison passes.
- All five existing operations and their referenced schemas match the approved
  1.1.0 baseline in the locked contract tests.
- Locked tests and forbidden files match their starting-checkout hashes.

Ordinary pytest hangs in this execution sandbox because asyncio's cross-thread
selector wakeup does not fire. A minimal event-loop-only reproduction also hangs.
The full suite was run with `/tmp/us1_pytest_runner.py`, which caps selector waits
at 10 milliseconds before invoking pytest. This temporary runner changes no
repository files, tests, application behavior, or dependencies. Rerun ordinary
`pytest -q` in the release environment. Existing dependency deprecation and fixture
serialization warnings remain.
