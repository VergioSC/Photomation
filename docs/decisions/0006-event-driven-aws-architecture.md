# 0006 — Event-driven AWS architecture (Phase 3)

- Status: accepted (foundation); modules land incrementally
- Date: 2026-12-25
- Phase: 3 (event-driven, cloud-native pipeline)

## Context

Thesis contribution #1 is a scalable, event-driven, cloud-native pipeline on
AWS, provisioned entirely with Terraform and deployed through CI/CD. The single-
container app (Phases 0-2) is the baseline it is measured against. This ADR
fixes the shape of that pipeline and the cost/safety rules every module follows,
so the modules can be built one at a time without re-litigating the design.

## Target flow

```
Browser --presigned PUT--> S3 (originals, per-user prefix)
S3 ObjectCreated --> SQS (+ dead-letter queue)
SQS --> Workers (ECS Fargate, autoscaled on queue depth; Lambda-container variant for comparison)
Workers --> DynamoDB (per-photo scores, atomic batch counter)
Batch complete --> Aggregator (burst grouping, percentile ranking, picks)
Web tier (stateless Flask on ECS behind an ALB) --> reads DynamoDB, serves the review UI
```

## Decisions

### D1 — Region and settings
Default region `ap-southeast-1` (Singapore, closest to Malaysia). Python 3.14
for the worker (ONNX Runtime verified on it, ADR 0003). CPU-only (ADR 0003, 0004).
No custom domain for the FYP: the ALB's own DNS name over HTTP, or an ALB
default certificate, is enough. All configurable via variables.

### D2 — Cost safety is structural, not a reminder
- **Budget module first**, before any billable resource. A monthly AWS Budgets
  alarm emails the owner at 50%/80%/100% of a cap, so a runaway resource is
  caught early.
- **Every resource tagged `project = photomation-fyp`** via a shared
  `default_tags` on the AWS provider, so the whole project is findable and
  tear-down is one filter.
- **No NAT gateway** (a NAT gateway is ~$30/month idle). Private subnets reach
  AWS services through **VPC endpoints** (S3, DynamoDB via gateway endpoints;
  SQS, ECR, CloudWatch Logs via interface endpoints) instead.
- **DynamoDB on-demand** (pay per request, zero idle cost) rather than
  provisioned capacity.
- **Scale-to-zero workers**: the Fargate worker service autoscales on queue
  depth and can sit at zero tasks when the queue is empty.
- **Lifecycle expiry** on uploaded originals (e.g. 7 days), so a forgotten
  bucket does not accumulate storage cost or hold photos longer than needed.

### D3 — Remote state with locking
A `bootstrap` stack creates an S3 bucket (versioned, encrypted, public access
blocked) and a DynamoDB lock table for Terraform state. It uses local state
itself (the chicken-and-egg: it is what creates the remote backend). Every
other stack uses the S3 backend, so state is shared and locked, and a laptop
dying mid-apply does not corrupt it.

### D4 — Compute-agnostic worker core
One handler function does the work (download one object, score it, conditional
write to DynamoDB, increment the batch counter). Two thin entrypoints wrap it:
an SQS-poller container for Fargate, and a Lambda handler for the Lambda
variant. This lets Phase 4 benchmark Fargate vs Lambda fairly, on the same core.

### D5 — Idempotency and resilience
SQS delivers at least once, so the worker writes each photo's result with a
**conditional write** (write only if this photo's result is not already
present), making reprocessing a no-op. The batch counter is incremented
atomically. Poison messages go to a **dead-letter queue** after a bounded
number of receives. The SQS visibility timeout is set above the worst-case
per-photo processing time so a slow photo is not redelivered mid-flight.

### D6 — Security
Short-lived presigned upload URLs; size and content-type limits; per-user key
prefixes in S3; secrets in SSM Parameter Store / Secrets Manager, never in
code; encryption at rest on S3 and DynamoDB; block all public access on S3.
Cognito replaces the single Basic Auth password for the hosted web tier. The
privacy story for photographers: data stays in the user's own AWS account, and
originals auto-expire.

### D7 — Least privilege IAM
Separate roles for web, worker, aggregator, and the CI deploy principal, each
scoped to exactly what it needs (e.g. the worker may read the uploads bucket and
write the scores table and nothing else). CI authenticates with **GitHub OIDC**,
so there are no long-lived AWS keys in the repo or CI secrets.

### D8 — Terraform tooling
`.tf` files target Terraform >= 1.6 / OpenTofu >= 1.6 (identical syntax).
`terraform fmt` and `terraform validate` run in CI, plus a security scanner
(tflint + checkov or tfsec) with findings recorded. `terraform plan` on pull
requests; apply only with manual approval.

## Consequences

- Modules are built and validated one at a time (`bootstrap` + `budget` first).
  Each is a small, reviewable change, not one giant infra drop.
- Nothing is applied by the agent. Every stack is written, `fmt`'d and
  `validate`'d locally, with the apply commands handed to the owner.
- The design is fixed enough that later modules slot in without re-deciding
  region, state, cost rules, or security posture.
- The baseline for Phase 4's evaluation is the Phase 0 single-container app;
  this pipeline is what gets compared against it on scalability, cost and
  resilience.

## Not decided here

Exact instance/memory sizes (tuned in Phase 4 against measurements), the
aggregator's trigger mechanism (DynamoDB Streams vs a counter-threshold event —
chosen when that module is built), and whether the web tier keeps SSE or moves
to polling (kept simple; decided when the web-tier module lands).
