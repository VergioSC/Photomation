"""The scoring worker: one S3 object in, one DynamoDB result out.

handler.process_object is the compute-agnostic core. sqs_poller and
lambda_handler are the two thin entrypoints over it, so Fargate and Lambda run
the same code and can be benchmarked fairly (ADR 0006, D4).
"""
