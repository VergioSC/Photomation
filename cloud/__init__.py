"""Cloud pipeline: the worker and aggregator that run the scoring in AWS.

The web tier hands a shoot to S3; S3 events drive SQS; workers score one photo
each into DynamoDB; the aggregator groups bursts and ranks once the batch is
done. The scoring itself is the same pure core the local app uses (scoring.py),
so a photo gets the identical verdict in the cloud and on a laptop.
"""
