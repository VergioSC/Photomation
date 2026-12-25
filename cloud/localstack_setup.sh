#!/usr/bin/env bash
# Create the bucket, queues and tables inside a running LocalStack, so the
# offline pipeline has something to read and write. Mirrors what the Terraform
# creates in real AWS, but with the AWS CLI against the LocalStack endpoint, so
# NOTHING here touches a real account.
#
# Needs: a running `docker compose up -d localstack`, and either the awscli
# (`pip install awscli`) or `docker compose exec localstack awslocal ...`.
set -euo pipefail

ENDPOINT="${AWS_ENDPOINT_URL:-http://localhost:4566}"
REGION="${AWS_DEFAULT_REGION:-ap-southeast-1}"
export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION="$REGION"

aws() { command aws --endpoint-url "$ENDPOINT" "$@"; }

BUCKET=photomation-fyp-uploads
WORK=photomation-fyp-work
DLQ=photomation-fyp-dlq

echo "Creating bucket $BUCKET"
aws s3api create-bucket --bucket "$BUCKET" \
  --create-bucket-configuration LocationConstraint="$REGION" >/dev/null 2>&1 || true

echo "Creating queues"
aws sqs create-queue --queue-name "$DLQ" >/dev/null
aws sqs create-queue --queue-name "$WORK" >/dev/null

echo "Creating tables"
aws dynamodb create-table --table-name photomation-fyp-scores \
  --attribute-definitions AttributeName=batch_id,AttributeType=S AttributeName=photo_key,AttributeType=S \
  --key-schema AttributeName=batch_id,KeyType=HASH AttributeName=photo_key,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST >/dev/null 2>&1 || true
aws dynamodb create-table --table-name photomation-fyp-batches \
  --attribute-definitions AttributeName=batch_id,AttributeType=S \
  --key-schema AttributeName=batch_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST >/dev/null 2>&1 || true

echo "Wiring S3 -> SQS notification"
QURL=$(aws sqs get-queue-url --queue-name "$WORK" --query QueueUrl --output text)
QARN=$(aws sqs get-queue-attributes --queue-url "$QURL" \
  --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)
aws s3api put-bucket-notification-configuration --bucket "$BUCKET" \
  --notification-configuration "{
    \"QueueConfigurations\": [{
      \"QueueArn\": \"$QARN\",
      \"Events\": [\"s3:ObjectCreated:*\"],
      \"Filter\": {\"Key\": {\"FilterRules\": [{\"Name\": \"prefix\", \"Value\": \"uploads/\"}]}}
    }]
  }" >/dev/null

echo "Done. Upload a photo and watch the worker:"
echo "  aws --endpoint-url $ENDPOINT dynamodb put-item --table-name photomation-fyp-batches \\"
echo "    --item '{\"batch_id\":{\"S\":\"demo\"},\"total\":{\"N\":\"1\"},\"done\":{\"N\":\"0\"}}'"
echo "  aws --endpoint-url $ENDPOINT s3 cp photo.jpg s3://$BUCKET/uploads/demo/photo.jpg"
