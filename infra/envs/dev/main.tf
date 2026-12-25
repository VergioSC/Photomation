# The dev composition: wires the modules together for one deployment.
#
# Right now it contains only the budget alarm - the safe foundation. Later
# phases add network, storage, queue, database, compute and the rest here, each
# reading the bootstrap remote state. The budget is deployed FIRST:
#
#   terraform apply -target=module.budget
#
# so the cost safety net exists before any billable resource.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }

  # Remote state, created by infra/bootstrap. Fill these in from the bootstrap
  # outputs (state_bucket, lock_table) before `terraform init`. Kept here as a
  # partial config; pass the bucket at init time or uncomment and edit.
  backend "s3" {
    # bucket         = "photomation-fyp-tfstate-CHANGEME"
    # key            = "envs/dev/terraform.tfstate"
    # region         = "ap-southeast-1"
    # dynamodb_table = "photomation-fyp-tf-locks"
    # encrypt        = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project   = "photomation-fyp"
      managedby = "terraform"
      stack     = "dev"
    }
  }
}

# The cost safety net. Apply this first:  terraform apply -target=module.budget
module "budget" {
  source                = "../../modules/budget"
  name                  = "photomation-fyp-monthly"
  monthly_limit_usd     = var.monthly_budget_usd
  alert_emails          = var.budget_alert_emails
  filter_by_project_tag = var.budget_filter_by_project_tag
}
