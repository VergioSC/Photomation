# Network: a small VPC with NO NAT gateway.
#
# A NAT gateway costs ~$30/month just to exist, plus data charges, and the
# whole point of this project is a cheap, scale-to-zero pipeline. So private
# subnets never route to the internet through a NAT; instead they reach the AWS
# services they need through VPC endpoints:
#
#   - S3 and DynamoDB via GATEWAY endpoints (free).
#   - SQS, ECR (api + dkr), CloudWatch Logs via INTERFACE endpoints (priced per
#     hour + per GB, but far cheaper than a NAT and only for what is used).
#
# Public subnets exist only for the load balancer. The workers run in private
# subnets with no public IPs.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

data "aws_region" "current" {}

locals {
  # Two AZs is enough for an FYP and keeps interface-endpoint cost down (they
  # are billed per AZ). Subnets are carved from the VPC CIDR deterministically.
  az_names = slice(var.availability_zones, 0, var.az_count)
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.name}-vpc" }
}

# Public subnets: one per AZ, for the ALB only.
resource "aws_subnet" "public" {
  count                   = var.az_count
  vpc_id                  = aws_vpc.main.id
  availability_zone       = local.az_names[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-public-${count.index}", tier = "public" }
}

# Private subnets: one per AZ, for the workers and web tasks. No public IPs.
resource "aws_subnet" "private" {
  count             = var.az_count
  vpc_id            = aws_vpc.main.id
  availability_zone = local.az_names[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, count.index + 8)
  tags              = { Name = "${var.name}-private-${count.index}", tier = "private" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.name}-igw" }
}

# Public route table: out to the internet via the IGW (for the ALB).
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${var.name}-public-rt" }
}

resource "aws_route_table_association" "public" {
  count          = var.az_count
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Private route table: NO default route to the internet (no NAT). Only the
# gateway-endpoint routes (S3, DynamoDB) are attached to it.
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.name}-private-rt" }
}

resource "aws_route_table_association" "private" {
  count          = var.az_count
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# ---- Gateway endpoints (free): S3 and DynamoDB ----
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  tags              = { Name = "${var.name}-s3-endpoint" }
}

resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  tags              = { Name = "${var.name}-dynamodb-endpoint" }
}

# ---- Interface endpoints: SQS, ECR, CloudWatch Logs ----
# Security group allowing HTTPS from inside the VPC to the endpoints.
resource "aws_security_group" "endpoints" {
  name_prefix = "${var.name}-vpce-"
  description = "Allow HTTPS from the VPC to interface endpoints"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "HTTPS from within the VPC"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.name}-vpce-sg" }

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  interface_services = toset([
    "sqs",
    "ecr.api",
    "ecr.dkr",
    "logs",
  ])
}

resource "aws_vpc_endpoint" "interface" {
  for_each            = local.interface_services
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.${each.value}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true
  tags                = { Name = "${var.name}-${replace(each.value, ".", "-")}-endpoint" }
}
