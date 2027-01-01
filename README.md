# Imran Khan Mohammed

**AI security tooling · Applied ML · Data infrastructure**  
Chicago, Illinois · [LinkedIn](https://www.linkedin.com/in/imrankhan1294/)

I build tools for controlling what agents can read, which actions they can take, and how operators can verify what happened. My other work covers machine learning under distribution shift, local model training and migration correctness.

## Featured engineering projects

### [Agent Security Tools](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security)

Four installable projects for teams running agents and language models. Each has a command-line entry point, an operator guide and executable tests.

| Project | What you can use |
| --- | --- |
| [Toolgate](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security/toolgate) | Put an existing MCP server behind an allowlist. Review an exact call, spend a durable run budget and verify the audit trail against an external checkpoint. |
| [Scope Index](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security/scope-index) | Serve searchable documents to an MCP client with tenant-bound identities, document-level permissions and atomic ACL refreshes. |
| [PolicyKit](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security/policykit) | Filter chat requests and responses, gate tool catalogs in CI, inspect vendored artifacts and identify unapproved model usage in telemetry. |
| [Wasm Task Runner](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security/wasm-task-runner) | Run a compiled numeric function with zero host imports, bounded CPU and memory, and a hard wall deadline. |

[Install the tools](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-security#install-from-a-checkout) · [Clean-install quickstart](https://github.com/imrankhan1294/imrankhan1294/blob/main/projects/agent-security/distribution/QUICKSTART.md) · [Builds and test runs](https://github.com/imrankhan1294/imrankhan1294/actions/workflows/agent-security-tools.yml)

### [Agent Boundary Lab](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-boundary-lab)
**AI agent security · permission-aware retrieval · transactional approval · concurrency**

Can a retrieval agent still release a document after its reviewer approves it and the requester's access changes? This offline Python and SQLite lab rechecks authorization at release, filters documents before scoring and enforces a durable per-run search budget.

- Permission-aware top-1 matched an independent oracle in **1,296 synthetic ACL cases**. Filtering a one-slot shortlist after ranking lost the eligible fallback in **927**.
- In a **16-worker** test, concurrent retries produced one queue entry. A separate shared-budget race admitted exactly five searches against a five-call limit. [Code, tests and reproduction](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/agent-boundary-lab)

### [Local Model Foundry](https://github.com/imrankhan1294/local-model-foundry)
**Language model pretraining from scratch · free community tutorial**

A beginner-friendly, reproducible PyTorch lab with tokenizer training, causal attention, validation, checkpoint/resume and a larger GPU-ready architecture. No hosted API or pretrained weights needed.

- A complete CPU smoke run reduced held-out synthetic text loss from **6.1051 to 3.5789** over 80 optimizer steps, including a restart.
- Four automated tests passed, including exact CPU resume equivalence and causal masking. [Reproduction and limitations](https://github.com/imrankhan1294/local-model-foundry/blob/main/TEST_RESULTS.md)
- The larger 111M-parameter configuration is a scaling template, not a frontier-model benchmark; GPU performance remains unmeasured.

### [PlanExpiry Lab](https://github.com/imrankhan1294/planexpiry-lab)
**Agent reliability, evidence-aware decision-making and applied ML**

An offline research lab for agents that must decide when to recheck evidence, when to abstain, and how to avoid repeating an action after an interrupted execution.

- **256 synthetic retrieval cases:** version-matched search agreed with exhaustive top-k ranking in every case; mixed-generation bounds missed the winner in all 128 deliberately targeted updates. [Experiment](https://github.com/imrankhan1294/planexpiry-lab/blob/main/retrieval-prefix-bound/SNAPSHOT.md)
- **Crash-recovery experiments:** compare retry policies, durable identities and atomic receipts using isolated SQLite processes. [Methods and code](https://github.com/imrankhan1294/planexpiry-lab/blob/main/durable-intent.py)
- **Forecasting and calibration:** use public electricity-demand data and synthetic shifted scenarios to test whether uncertainty intervals stay reliable when feedback arrives late. [Forecast study](https://github.com/imrankhan1294/planexpiry-lab/tree/main/research/forecast-feedback)

### [Risk-gated edge inference](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/risk-gated-cascade)
**Applied ML · selective inference · exact-binomial risk control · distribution shift**

A reproducible local two-model cascade for digit recognition. A calibrated gate avoids **53.56% of fallback invocations** on 20 repeated clean test splits, with 98.36% end-to-end accuracy versus 98.81% for always using the fallback. A one-column shift of the 8×8 feature grid raises the accepted edge error to 21.70%, illustrating why calibration does not transfer automatically to changed inputs. The [original UCI train/test cohort audit](projects/risk-gated-cascade/COHORT.md) shows a 5.62% edge error on clean test data despite a passing calibration bound; batch throughput rises 2.36–2.64×, but the quality target fails. A [paired shift diagnostic](projects/risk-gated-cascade/SHIFT.md) finds that border clipping alone cost one net correct prediction, while moving the remaining content cost 499 on the same 1,797-image cohort. [Results and limitations](https://github.com/imrankhan1294/imrankhan1294/tree/main/projects/risk-gated-cascade#measured-results)

### [Migration Parity Lab](https://github.com/imrankhan1294/migration-parity-lab)
**Data engineering, database validation and ML-based drift triage**

A read-only Python cutover investigation agent that reconciles records by business key, reports evidence and abstains when information is incomplete. Its separate synthetic benchmark compares deterministic checks with learned inspection policies.

- On 180 fixed synthetic test cases, row-count-only validation missed 108 of 126 defects. [Evaluation](https://github.com/imrankhan1294/migration-parity-lab/blob/main/EVALUATION.md)
- Twenty independent retraining experiments test whether robust routing withstands distribution shift; the noise-shift tradeoff exposed lower false positives **and** lower recall. [Repeated experiment](https://github.com/imrankhan1294/migration-parity-lab/blob/main/repeated_robust_routing.py)
- The [PostgreSQL parity demonstration](https://github.com/imrankhan1294/migration-parity-lab/blob/main/PAGILA_PARITY.md) shows why matching global totals is insufficient to establish correctness.

## Technical focus

| Area | Technologies and methods |
| --- | --- |
| AI & ML | Agent evaluation, uncertainty calibration, forecasting, retrieval, model evaluation |
| Data | Python, SQL, PostgreSQL, SQL Server, Db2, data integration, reconciliation |
| Cloud | AWS, Azure, cloud-native data platforms, migration and modernization |
| Engineering | Reproducible experiments, automated tests, benchmarks, evidence traces |

## Engineering notes

Results are linked to runnable methods and their assumptions. Synthetic fixtures are clearly identified; no production reliability claims are made from simulated data. The strongest lesson from these experiments is often a failure case rather than a headline metric.

**Interested in applied AI, ML engineering, data platforms or open-source collaboration?** [Connect on LinkedIn](https://www.linkedin.com/in/imrankhan1294/).
