# Payments API Automation

> **An API automation framework written the way a fintech team needs it: typed clients, a tenant per test, real webhooks captured in-process, and the OpenAPI document as a contract.**

[![CI](https://github.com/GeekingDEVIL/payments-api-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/GeekingDEVIL/payments-api-automation/actions/workflows/ci.yml)
[![Allure report](https://img.shields.io/badge/Allure-report-6f2da8?logo=qameta&logoColor=white)](https://geekingdevil.github.io/payments-api-automation/)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-8-0A9EDC?logo=pytest&logoColor=white)
![Tests](https://img.shields.io/badge/tests-143-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)

<p align="center">
  <img src="docs/images/allure-overview.png" alt="Allure overview: 143 test cases, 100% passed, 11 suites from payouts to smoke, environment shows api.base.url and suite.version" width="920">
</p>
<p align="center"><em>Allure overview of one full run: 143 cases, 11 suites, 8.5 s wall clock</em></p>

<table>
  <tr>
    <td align="center"><img src="docs/images/allure-behaviors.png" alt="Allure behaviors view grouped by Contract, Deposits, Ledger, Payouts, Performance, Platform, Resilience, Security, Wallets, Webhooks" width="920"><br><em>Behaviors: the same run grouped by epic, so a product owner can read it</em></td>
  </tr>
</table>

An API test automation framework for a payments platform, written the way I would build one for a
fintech team: layered typed clients, independent tenants per test, **real webhook delivery captured by an
in-process receiver**, **contract checks against the live OpenAPI document**, idempotency and concurrency
tests, fault-injection coverage and Allure reporting with history on GitHub Pages.

The system under test is [fintech-payments-sandbox](https://github.com/GeekingDEVIL/fintech-payments-sandbox),
a realistic payments backend (wallets, deposits, payouts, ledger, signed webhooks, idempotency keys). This
suite found three defects in it during development: a race in the idempotency guard that let concurrent
retries create duplicate payouts, fault injection that ran before authentication, and a money schema that
was looser than the API's behaviour. All three are fixed in the sandbox and pinned by tests here.

## At a glance

| | |
| --- | --- |
| **What** | pytest suite for the fintech-payments-sandbox covering auth, wallets, deposits, payouts, ledger, idempotency, webhooks, contract, resilience and SLOs |
| **Key numbers** | 143 tests across 11 areas, 100% green in under 10 s with xdist, 3 sandbox defects found and fixed while writing it |
| **Stack** | Python 3.12 · pytest 8 · httpx · pydantic · pytest-xdist · Allure · Docker Compose · GitHub Actions |
| **What it proves** | Independent merchants per test so parallel runs never collide, an in-process webhook receiver that asserts signatures and retries, concurrency tests for idempotency keys |
| **Run it** | `make test` against a local sandbox, or `make up` for the Compose stack |

## Contents

- [What is covered](#what-is-covered)
- [Architecture](#architecture)
- [Running it](#running-it)
- [CI](#ci)
- [Design decisions](#design-decisions)
- [Project layout](#project-layout)
- [Author](#author)
- [Part of the QA engineering portfolio](#part-of-the-qa-engineering-portfolio)
- [License](#license)

## What is covered

| Area | Tests | Highlights |
| --- | --- | --- |
| Smoke | 4 | health, readiness, request-id propagation, OpenAPI served |
| Authentication & tenant isolation | 14 | missing/invalid/empty keys, admin vs merchant keys, key rotation, cross-merchant 404s on every resource |
| Wallets | 21 | all eight currencies, normalisation, one-per-currency conflict, pagination maths and bounds, money-as-string |
| Deposits | 15 | pending → confirmed → ledger, address format per currency, double confirmation, failed deposits, filters, optional idempotency |
| Payouts | 36 | reserve/settle/release accounting, bank and crypto destinations, IBAN mod-97 across four countries, BIC rules, chain/currency mismatch, field-level validation messages |
| Idempotency | 9 | byte-identical replay, missing/overlong/reused keys, per-merchant scoping, failures not memoised, **5 concurrent requests → exactly one payout** |
| Ledger & reports | 6 | running balance invariant, sum of ledger = balance per wallet, filters, ordering, CSV equals JSON |
| Webhooks | 13 | signature verified independently, subscription filtering, retries after 500 with per-attempt log, manual retry, deactivated endpoints, registration validation |
| Resilience | 11 | forced 500/429/timeout/malformed JSON, scenarios need auth, one error envelope for every status, invalid JSON is 422 |
| Contract | 11 | every documented path exists, responses in every state validate against `/openapi.json`, the validator itself is tested |
| SLO | 3 | p95 latency budgets on read, write and list-with-history |

Every test provisions its own merchant through the admin API, so the suite runs in parallel
(`pytest -n auto`) with no shared state. Test data is left in the sandbox on purpose: when something fails,
the merchant id in the Allure report leads straight to the records.

## Architecture

```mermaid
flowchart LR
    subgraph Tests["tests/ (pytest, markers, xdist)"]
        T1[smoke · auth · wallets · deposits]
        T2[payouts · idempotency · ledger]
        T3[webhooks · resilience · contract · slo]
    end

    subgraph Framework["src/payments_api"]
        F[PaymentsApi facade<br/>wallets · deposits · payouts · transactions · webhooks · simulate]
        H[ApiClient<br/>httpx · timing · redaction · Allure attachments]
        M[Typed models<br/>pydantic, extra=forbid]
        C[OpenApiContract<br/>live spec + jsonschema]
        R[WebhookReceiver<br/>threaded HTTP server, signature check]
        D[Factories<br/>valid IBANs, BICs, addresses]
    end

    subgraph SUT["fintech-payments-sandbox"]
        API[(REST API)]
        WH[Webhook dispatcher]
    end

    T1 & T2 & T3 --> F --> H --> API
    T3 --> C -.-> API
    F --> M
    T1 & T2 & T3 --> D
    WH -- "signed POST" --> R
    T3 --> R
```

### A webhook test, end to end

```mermaid
sequenceDiagram
    participant T as Test
    participant R as WebhookReceiver (in-process)
    participant S as Sandbox
    T->>R: start on random port
    T->>S: POST /v1/webhooks {url: http://host:port/hook, events: [deposit.confirmed]}
    S-->>T: 201 {id, secret}
    T->>S: create deposit, POST /v1/simulate/deposits/{id}/confirm
    S-->>T: 200 confirmed
    S->>R: POST signed event (X-Sandbox-Signature, attempt 1)
    R-->>S: 200 ok
    T->>R: wait_for("deposit.confirmed")
    T->>T: verify HMAC with secret, assert payload
    T->>S: GET /v1/webhooks/{id}/deliveries
    S-->>T: [{attempt 1, success, 200, duration_ms}]
```

## Running it

### Against a local sandbox

```bash
# terminal 1: the system under test
git clone https://github.com/GeekingDEVIL/fintech-payments-sandbox && cd fintech-payments-sandbox
pip install -e . && SANDBOX_WEBHOOK_RETRY_SCHEDULE=1,2 uvicorn app.main:app --port 8000

# terminal 2: this suite
python -m venv .venv && source .venv/bin/activate
make install
make test                 # everything, in parallel
make smoke                # the PR gate
pytest -m "webhooks or idempotency"
pytest tests/contract -q
make allure-serve         # open the report locally
```

### Docker Compose (nothing installed locally)

```bash
make up    # builds the sandbox from GitHub, waits for /ready, runs the suite, exits with pytest's code
```

`SUT_REF=<branch-or-tag> make up` pins the sandbox version.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `API_BASE_URL` | `http://localhost:8000` | sandbox URL |
| `API_ADMIN_KEY` | `admin-dev-key-change-me` | provisions merchants |
| `WEBHOOK_PUBLIC_HOST` | `localhost` | hostname the sandbox uses to call back into the test receiver (`tests` under compose) |
| `API_TIMEOUT_SECONDS` | `10` | client timeout |
| `WEBHOOK_WAIT_SECONDS` | `15` | how long to wait for a delivery |
| `SLO_P95_MS` / `SLO_SAMPLES` | `500` / `20` | latency budget |

## CI

`.github/workflows/ci.yml`:

1. **quality**: ruff (lint + format) and mypy on `src` and `tests`.
2. **api-tests**: clones the sandbox at `main` (or the `sut_ref` input), starts it, runs the suite with
   four workers. Pull requests run `-m smoke`; `main`, the nightly schedule and manual runs execute
   everything. JUnit summary on the run, Allure results as an artifact.
3. **compose**: the whole stack through Docker Compose, the sandbox built from its repository.
4. **allure-report**: generates the report with history from the previous run and publishes it to
   GitHub Pages.

## Design decisions

- **Clients return responses, `_ok` helpers return models.** `api.payouts.create(...)` gives an
  `ApiResponse` for negative tests (status, error code, headers); `create_ok(...)` asserts 201 and returns
  a typed `Payout`. Tests read as intent, not as HTTP plumbing.
- **Models forbid extra fields.** Parsing a response into a pydantic model with `extra="forbid"` is a free
  contract check on every call: a new or renamed field fails the suite instead of silently passing.
- **The contract comes from the server, not a checked-in copy.** `OpenApiContract` fetches
  `/openapi.json` once per session and validates bodies against its component schemas with every `$ref`
  resolved. The validator is itself tested with a deliberately broken body.
- **Webhooks are received, not mocked.** A `ThreadingHTTPServer` per test on a random port gives each
  test its own inbox, a `fail_first_attempts` knob to provoke retries, and an independent HMAC
  implementation to verify signatures.
- **Factories are valid by construction.** IBANs carry a correct mod-97 checksum, BICs follow ISO 9362,
  addresses match their chain. A negative test then breaks exactly one thing (`corrupt_checksum`) and the
  assertion says why it should fail.
- **One merchant per test.** Isolation beats cleanup: parallel workers never collide, and failures are
  reproducible by merchant id. Data is intentionally not deleted.
- **Secrets never reach the report.** The HTTP layer attaches every request and response to Allure with
  `X-API-Key` and `X-Admin-Key` redacted.
- **Latency checks are guards, not benchmarks.** Three p95 budgets catch an endpoint that regressed; load
  and soak testing live in a separate k6 project.

## Project layout

```
src/payments_api/
  config.py        settings from environment / .env
  http.py          ApiClient, ApiResponse, Allure attachments, redaction
  models.py        strict pydantic views of every resource
  clients/         admin, wallets, deposits, payouts, transactions, webhooks, simulate, facade
  factories.py     merchants, IBAN/BIC/address generators, amounts, idempotency keys
  receiver.py      in-process webhook receiver
  signature.py     independent HMAC verification
  schema.py        OpenApiContract (live spec validation)
  schemas/         local JSON Schemas for the error and page envelopes
  polling.py       wait_until
tests/             one package per capability, markers declared in pyproject.toml
allure/            categories for the report
config/            env files for local and compose runs
```

## Author

**Akash Jadon** · SDET / QA Automation Engineer · Greater Noida (Delhi NCR), India

[![LinkedIn](https://img.shields.io/badge/LinkedIn-akash--jadon-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/akash-jadon-708aa3144)
[![GitHub](https://img.shields.io/badge/GitHub-GeekingDEVIL-181717?logo=github&logoColor=white)](https://github.com/GeekingDEVIL)

Four-plus years owning end-to-end quality for fintech and crypto payment platforms (a self-hosted stablecoin payments
product, a crypto and NFT marketplace), five-plus in tech: UI, API, mobile and webhook automation with Playwright,
Selenium, Appium and Rest Assured, the CI pipelines and reports around them, and lately LLM safety evaluation. This
portfolio is how I work: every suite targets a real system, finds real defects, and ships with its pipeline and its report.

## Part of the QA engineering portfolio

Fifteen repositories, one system under test, one way of working. Each suite is built to find real defects and ships with its pipeline and its report.

| Area | Repository | What it shows |
| --- | --- | --- |
| UI & BDD | [hrm-hybrid-test-framework](https://github.com/GeekingDEVIL/hrm-hybrid-test-framework) | Selenium 4 + Rest Assured + Cucumber/TestNG hybrid suite on OrangeHRM, Allure with history in CI |
| UI & BDD | [hrm-playwright-bdd-framework](https://github.com/GeekingDEVIL/hrm-playwright-bdd-framework) | Playwright + TypeScript + Cucumber BDD suite: UI, API and hybrid flows, traces on failure |
| UI & BDD | [mobile-appium-framework](https://github.com/GeekingDEVIL/mobile-appium-framework) | One screen model, two drivers: Android emulator, iOS simulator and device farms from one suite |
| UI & BDD | [selenium-grid-k8s-pipeline](https://github.com/GeekingDEVIL/selenium-grid-k8s-pipeline) | Selenium Grid on Kubernetes, nodes from zero with KEDA, timing-balanced shards, merged Allure |
| UI & BDD | [accessibility-visual-regression](https://github.com/GeekingDEVIL/accessibility-visual-regression) | axe + keyboard + ARIA + visual baselines, every check paired with a broken twin that must fail |
| System under test | [fintech-payments-sandbox](https://github.com/GeekingDEVIL/fintech-payments-sandbox) | Payments backend built to be tested: ledger, idempotency keys, signed webhooks, fault injection |
| API & integration | **payments-api-automation** (this repo) | 143 pytest tests, in-process webhook receiver, contract checks against the live OpenAPI document |
| API & integration | [contract-testing-pact](https://github.com/GeekingDEVIL/contract-testing-pact) | Consumer-driven contracts with Pact, a broker and can-i-deploy in CI, WireMock for the vendor |
| API & integration | [webhook-testing-toolkit](https://github.com/GeekingDEVIL/webhook-testing-toolkit) | TypeScript library + CLI that tests both sides of a webhook: Stripe, GitHub and Standard Webhooks signatures |
| API & integration | [api-security-testing](https://github.com/GeekingDEVIL/api-security-testing) | OWASP API Top 10 checks against a hardened target and a vulnerable twin, Schemathesis fuzzing |
| Performance & data | [k6-performance-testing](https://github.com/GeekingDEVIL/k6-performance-testing) | Seven workload models, SLOs as thresholds, baseline regression gate, Grafana dashboard |
| Performance & data | [database-testing-testcontainers](https://github.com/GeekingDEVIL/database-testing-testcontainers) | PostgreSQL ledger tests on three majors: migrations, constraints, races, query plans, reconciliation |
| AI quality | [llm-eval-harness](https://github.com/GeekingDEVIL/llm-eval-harness) | 61-case safety and accuracy eval with a regression gate, run offline in CI with fake personas |
| Process & tooling | [qa-engineering-playbook](https://github.com/GeekingDEVIL/qa-engineering-playbook) | Strategy, risk-based plan, traceability, bug reports and metrics, generated from one CSV source |
| Process & tooling | [test-automation-toolkit](https://github.com/GeekingDEVIL/test-automation-toolkit) | The same test helpers in TypeScript and Python, held equal by a golden parity file |

All repositories: <https://github.com/GeekingDEVIL?tab=repositories>

## License

MIT
