# Infrastructure (Terraform / OpenTofu)

All of Photomation's cloud infrastructure, as code. Nothing here is applied
automatically: every module is written, formatted and validated, and the exact
commands to apply it are documented. **No one runs `terraform apply` on your
behalf** — you do, after reading the plan.

> Written for Terraform ≥ 1.6 or OpenTofu ≥ 1.6. The `.tf` files are identical
> for both; examples below show `terraform`, substitute `tofu` if you use
> OpenTofu.

## Safety first

- The **budget alarm is built before anything billable.** Apply `budget`
  first; it emails you if spend crosses a cap, so a misconfigured resource
  cannot quietly run up a bill.
- Every resource is tagged `project = photomation-fyp`, so everything this
  project creates can be found and torn down together.
- Cost-conscious by default: no NAT gateway (VPC endpoints instead), DynamoDB
  on-demand, scale-to-zero workers, lifecycle expiry on uploaded originals.
- Region is a variable, default `ap-southeast-1` (Singapore).

## Layout

```
infra/
  bootstrap/     remote Terraform state: an S3 bucket + DynamoDB lock table.
                 Applied ONCE, first, with local state, then other stacks use it.
  modules/
    budget/      monthly AWS Budgets alarm -> email. Apply FIRST of the billables.
    network/     VPC, subnets, VPC endpoints. NO NAT gateway.
    storage/     S3 for uploads (block public, encrypt, lifecycle, CORS).
    queue/       SQS + dead-letter queue.
    database/    DynamoDB (on-demand): per-photo scores + batch counters.
    registry/    ECR for the worker/web images.
    compute/     ECS cluster, web service, worker service (autoscale on queue).
    lambda_worker/ the Lambda-container variant, for the benchmark comparison.
    alb/         application load balancer for the web tier.
    auth/        Cognito user pool (replaces the single Basic Auth password).
    observability/ CloudWatch dashboard + alarms (DLQ depth, oldest age, 5xx).
    iam/         least-privilege roles: web, worker, aggregator, CI deploy.
  envs/
    dev/         one composition wiring the modules for a dev deployment.
```

Modules are added phase by phase. This first change lays down `bootstrap` and
`budget` only — the safe foundation — plus the shared conventions. The rest
follow in later changes, each validated the same way.

## How to deploy (you run these, not the agent)

```bash
# 0. Pick your settings (region, budget email, monthly cap).
cp envs/dev/terraform.tfvars.example envs/dev/terraform.tfvars
#    edit envs/dev/terraform.tfvars

# 1. Remote state, once. Uses local state just to create the state backend.
cd infra/bootstrap
terraform init
terraform apply            # review the plan first

# 2. The budget alarm, FIRST of the billable stacks.
cd ../envs/dev
terraform init
terraform apply -target=module.budget   # the cost safety net, before the rest
```

The full stack and its apply order arrive with the later modules. Until then,
these two are all there is to deploy, and both are close to free (an empty S3
bucket, a tiny lock table, and a budget have negligible cost).

## Checks

Run before committing any infra change (CI will run these too, once wired):

```bash
terraform fmt -recursive -check
terraform validate     # per stack, after `terraform init -backend=false`
```
