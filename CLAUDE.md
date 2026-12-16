# Photomation FYP: agent brief

This file is read at the start of every session. Work **one phase at a time**
and do not start a phase until instructed.

---

## 1. Context

This is the **Photomation** repo (Python, Flask). It is the basis of a Final
Year Project at Asia Pacific University (BSc IT, Cloud Engineering).

**FYP title:** *A Scalable Cloud-Native Pipeline for Automated Photo Culling
Using Machine Learning and Event-Driven Architecture*

**The thesis in three contributions**
1. An **event-driven, cloud-native pipeline on AWS** (S3 → SQS → autoscaling
   workers → DynamoDB → aggregator), provisioned entirely with Terraform and
   deployed through CI/CD.
2. An **ML scoring stage** (subject-aware sharpness and/or embedding-based
   near-duplicate detection and/or a pretrained quality model) that is
   evaluated against the existing classical scorer on photographer-labelled
   data.
3. A **rigorous evaluation**: accuracy, scalability, cost per 1,000 photos, and
   resilience, with the current single-container app as the baseline.

**Product principles (already in the README, keep them):** originals are never
modified or deleted, the tool only suggests, and the photographer makes every
creative decision.

**Current state (from the repo):**
- `cull.py`: classical scoring (`blur_score_of` Laplacian variance,
  `signature_of` 64-bit dHash, `exposure_of`), `find_photos`, `load_image`
  (JPEG/PNG/HEIC/RAW), default blur threshold 100.
- `app.py`: Flask app. `/api/scan` scores the whole batch inside one request and
  streams progress over SSE. Also `/api/upload`, `/api/thumb`, `/api/apply`,
  `/api/reject`, `/api/health`, and the grading/editing routes.
- `storage.py` / `storage_s3.py`: `LocalStorage` and `S3Storage`.
  `S3Storage.sync_down` downloads the whole bucket to local disk, then
  everything runs locally.
- `config.py`: all settings from `PHOTOMATION_*` environment variables.
- `Dockerfile` (gunicorn, 1 worker, 8 threads), `.github/workflows/ci.yml`
  (tests, import check, image build, health check), tests are **plain asserts**
  run by `tests/run_all.py`.
- State lives on the local disk (`.cache`, `output/`, trash, `edits.json`).
  Auth is a single Basic Auth password.
- No ML yet. No Terraform. No queue.

## 2. Ground rules (apply to every phase)

1. **Read before changing.** Start by reading `README.md`, `config.py`,
   `storage.py`, `storage_s3.py`, `cull.py`, `app.py`, `tests/`. Do not rewrite
   code that works.
2. **Keep the suite green.** `python tests/run_all.py` must pass at every
   commit. Follow the existing test style (plain asserts, no new framework
   unless approved). Add tests for everything new.
3. **Scope freeze.** Do **not** modify or extend `edit.py`, `grade.py`,
   `lut.py`, `recipes.py`, `masks.py`, `recipes/`, or the grading UI. They are
   out of FYP scope. Only touch them if a refactor forces a trivial import
   change.
4. **Small steps.** One branch per phase, small commits with clear messages. No
   giant diffs.
5. **Ask when it matters.** If a decision has real trade-offs (cost, security,
   architecture), propose 2-3 options with a recommendation and wait. Record
   every significant decision as a short ADR in `docs/decisions/NNN-title.md`
   (context, options, decision, consequences). These feed the report.
6. **Honesty.** Never claim something works unless it was run. Report failures,
   flaky results, and negative findings plainly. If the classical method beats
   the ML method on some metric, say so.
7. **Cost and safety (important).**
   - Never commit secrets, keys, or personal photos. Add `.gitignore` rules for
     datasets, model weights, `*.tfstate`, `.terraform/`, `.env`.
   - **Never run `terraform apply`, `terraform destroy`, or any command that
     creates or deletes real AWS resources.** Write the code, run
     `terraform fmt` and `terraform validate`, and give the exact commands to
     run manually.
   - Unit and integration tests must not call real AWS. Use stubs, moto, or
     LocalStack.
   - Create the **AWS Budget alarm module first**, before any other billable
     resource. Tag every resource `project=photomation-fyp`.
   - Avoid expensive always-on components (NAT gateways, idle GPU instances,
     provisioned databases). Prefer VPC endpoints, on-demand DynamoDB,
     scale-to-zero where possible. Default region is a variable (suggest
     `ap-southeast-1`).
8. **Dependencies.** Minimal and pinned. Before choosing an ML library, **check
   that wheels exist for the Python version used**. CI currently uses Python
   3.14, and ML packages (onnxruntime, torch, etc.) may not support it. If not,
   pin the worker image to a supported version (3.12 or 3.13) and record it in
   an ADR.
9. **Licences.** Keep `docs/licences.md` listing every model, weight file, and
   library with its licence. Flag non-commercial licences. Academic use is fine,
   but it must be recorded.
10. **At the start of each phase:** give a short plan (files to change, new
    files, risks, open questions) and wait for go-ahead.

## 3. Phase 0: Baseline and refactor (no cloud yet)

Goal: make the scoring logic reusable and measurable without changing behaviour.

- Add a pure function `score_photo(source) -> PhotoScore` (dataclass: `name`,
  `width`, `height`, `blur`, `signature` as int, `exposure` fields,
  `load_error`, `elapsed_ms`). It takes bytes or a path, has no global state, no
  filesystem side effects, and is safe to call from many workers.
- Separate **scoring** from **decision**: a `decide(score, threshold)` function,
  and a pure `group_bursts(scores) -> groups` function (the fan-in step; it
  needs all scores, ordered).
- Keep the CLI and Flask behaviour identical. Add regression tests that prove
  outputs did not change.
- Fix known repo issues: `boto3` is not installed in the Docker image (add an
  optional `requirements-aws.txt` and install it in the image); the README
  roadmap says the Dockerfile was never built while another section says it was
  built and run, so make them consistent.
- Add `bench/local_baseline.py`: runs the existing single-process pipeline over
  a folder and writes `bench/results/baseline-<date>.json` with total time,
  per-photo time (mean/p50/p95), peak memory, CPU count, photo count, git SHA.
  This is the thesis baseline.

**Done when:** tests green, baseline script produces results on a sample folder,
README consistent.

## 4. Phase 1: Dataset and evaluation foundation

Goal: be able to measure accuracy honestly **before** any ML.

- **Blind labelling tool** (`eval/label_tool/`): a minimal page or CLI that
  shows one photo, an index number, and two buttons (Keep / Cull) with keyboard
  shortcuts (K, X, U to undo, S to save). It must show **no scores, flags, or
  system decisions**. It saves JSON with `source: "human"`, `shoot_id`,
  filename, label, timestamp; it is resumable and autosaves.
- **Dataset layout and schema** (`eval/README.md`): `shoot_id`, `filename`,
  `label`, `labeller`, `labelled_at`, `split`. **Split by shoot, not by photo**,
  to avoid leakage between train and test. Reserve whole shoots as a held-out
  test set. Photos stay **outside git** (local folder or S3); only label files
  and metadata are committed.
- **Metrics** (`eval/metrics.py`): precision, recall, F1 for the cull class;
  **keepers destroyed** (keepers wrongly culled) and **culls found** reported
  separately; confusion matrix; paired bootstrap confidence intervals when
  comparing two scorers on the same photos. Unit-test with synthetic data.
- Provide a script that scores a labelled shoot with the classical baseline and
  prints the metrics. This is the accuracy baseline.

**Done when:** a shoot can be labelled, and the classical baseline run against
those labels with confidence intervals.

## 5. Phase 2: ML scoring stage

Goal: an ML scorer that is measured against the classical one. Do not assume ML
wins.

- Define a `Scorer` interface and implement `ClassicalScorer` (wraps Phase 0)
  and `MLScorer`.
- Candidates to try, **one at a time**, keeping only what improves held-out
  results:
  1. **Subject-aware sharpness:** detect the subject (lightweight detector or
     face/saliency model), compute sharpness inside the subject region versus
     the whole frame.
  2. **Embedding-based near-duplicate detection** (e.g. CLIP, DINOv2, or a small
     CNN embedding with cosine similarity) compared with the current dHash.
  3. A **pretrained image-quality model**, if the licence is acceptable for
     academic use.
- Prefer CPU inference with ONNX Runtime to keep the container small. Record for
  each model: file size, load time, per-photo latency, peak memory, CPU vs GPU.
- Do not commit weights. Add a download script with checksums. Document the
  trade-off between baking weights into the image and fetching from S3 at start.
- `eval/run_experiment.py`: runs scorers on held-out shoots and writes a metrics
  table and CSV, with ablations: classical only, ML only, fused. Include
  failure-case examples (file names only).

**Done when:** a reproducible experiment shows classical vs ML vs fused on
held-out shoots, with confidence intervals and an honest summary.

## 6. Phase 3: Event-driven AWS architecture

Target flow:

```
Browser --presigned PUT--> S3 (originals, per-user prefix)
S3 ObjectCreated --> SQS (+ dead-letter queue)
SQS --> Workers (ECS Fargate, autoscaled on queue depth; Lambda-container variant for comparison)
Workers --> DynamoDB (per-photo scores, atomic batch counter)
Batch complete event --> Aggregator (burst grouping, percentile ranking, picks)
Web tier (stateless Flask on ECS behind an ALB) --> reads DynamoDB, serves the review UI
```

**Application code**
- Extend the storage layer with a repository interface (`LocalRepo` for dev,
  `DynamoRepo` for cloud) so local mode keeps working.
- Web tier endpoints: `POST /api/batches` (create batch, return `batch_id` and
  presigned PUT URLs), `POST /api/batches/<id>/complete`,
  `GET /api/batches/<id>` (status and progress),
  `GET /api/batches/<id>/results`. Polling is fine; keep SSE only if it stays
  simple. No local-disk state in the cloud path.
- **Worker** (`cloud/worker/`): receives one S3 object event, downloads that
  single object, calls the scorer, writes the result with a **conditional write
  so processing is idempotent** (SQS delivers at least once), increments the
  batch counter atomically, and exits the message handling cleanly. Poison
  messages must end in the DLQ after a bounded number of retries. Set the
  visibility timeout above the maximum processing time.
- **Compute-agnostic core:** one handler function, with two thin entrypoints
  (SQS poller container for Fargate, Lambda handler for the Lambda variant), so
  both can be benchmarked fairly.
- **Aggregator:** triggered once when the batch counter reaches the total; must
  be idempotent. Computes burst groups and batch-relative ranking.
- Structured JSON logs including `batch_id`, `photo_key`, `duration_ms`, and
  custom metrics for per-photo latency and failures.

**Infrastructure (Terraform in `infra/`, modules)**
- `bootstrap` (remote state: S3 backend with locking), `budget` (monthly budget
  and email alerts, **first**), `network` (no NAT gateway; VPC endpoints for S3,
  DynamoDB, SQS, ECR as needed), `storage` (S3 with block public access,
  encryption, lifecycle expiry for originals, CORS for presigned uploads),
  `queue` (SQS and DLQ), `database` (DynamoDB on-demand), `registry` (ECR),
  `compute` (ECS cluster, web service, worker service with target-tracking
  autoscaling on queue depth), `lambda_worker`, `alb`, `auth` (Cognito user pool
  replacing Basic Auth), `observability` (CloudWatch dashboard and alarms: DLQ
  depth above zero, oldest message age, 5xx rate), `iam` (least privilege,
  separate roles for web, worker, aggregator, and CI deploy).
- Security: short-lived presigned URLs, size and content-type limits, per-user
  key prefixes, secrets in SSM or Secrets Manager, encryption at rest, a
  retention and auto-delete policy. Document how data stays inside the user's
  own account.
- Run `terraform fmt`, `terraform validate`, and a security scanner (tflint and
  checkov or tfsec) in CI. Record findings and fixes.

**CI/CD**
- Extend `.github/workflows/ci.yml`: lint, tests, image build, push to ECR using
  **GitHub OIDC** (no long-lived keys), `terraform plan` on pull requests, and
  apply only with manual approval.

**Local parity:** a `docker-compose.yml` with LocalStack (or moto) so the whole
pipeline runs offline. Integration tests: upload N synthetic images, results
appear; the same message delivered twice produces one result; a poison image
lands in the DLQ; a killed worker mid-batch loses nothing.

**Done when:** the full pipeline runs locally against LocalStack with passing
integration tests, the Terraform validates and plans cleanly, and the exact
deploy commands are documented.

## 7. Phase 4: Evaluation harness (the thesis chapter)

Build reproducible scripts under `bench/` (`make bench` or equivalent). Every
run records git SHA, config, region, date, instance or memory settings.

- **Scalability:** batches of 50, 500, and 2,000 photos; workers fixed at 1, 2,
  4, 8, 16 and with autoscaling. Report total wall time, photos per minute,
  queue wait, per-photo p50 and p95, speedup and efficiency versus the Phase 0
  baseline.
- **Cost:** cost per 1,000 photos for Lambda vs Fargate vs EC2 spot (and GPU
  only if the ML model needs it). Compute from measured duration and memory
  times the published price; keep prices in a dated file with the source and
  assumptions.
- **Resilience:** kill workers mid-batch, inject poison files, simulate
  throttling. Verify no lost or duplicated results and correct DLQ behaviour.
- **Cold starts** for the Lambda variant.
- **Accuracy:** reuse Phase 2.
- Outputs: CSV plus charts in `bench/results/`. Add `scripts/teardown.sh` and
  print a cost warning before any benchmark that creates resources.

## 8. Phase 5: Observability, documentation, report support

- CloudWatch dashboard, alarms, and runbook (`docs/runbook.md`).
- `docs/architecture.md` with Mermaid diagrams: system context, containers,
  upload-to-result sequence, data model, event flow.
- Short threat model (STRIDE-style) and privacy notes (`docs/security.md`).
- `docs/report-notes.md`: a dated factual log of decisions, experiments,
  numbers, and problems. Facts only, no prose for the report.
- UI work stays minimal: upload via presigned URLs, progress, results grid with
  keep/reject suggestions and the ability to override. No new features.

## 9. Questions to ask before Phase 3

AWS account and region; whether there are credits; whether there is a domain for
HTTPS; how many labelled shoots exist (aim for at least 5 shoots and about 1,500
photos); whether the ML model needs a GPU; and the Python version to standardise
on.

## 10. Definition of done for the whole project

- Tests, linting, and security scans pass in CI.
- One command (or short documented sequence) provisions the whole system from
  Terraform, and one command tears it down.
- The evaluation scripts reproduce every number and chart in the report.
- Every architectural decision has an ADR, and every model and library has a
  licence entry.
