"""The aggregator: the fan-in step, run once a batch is fully scored.

Individual photos are scored independently by the workers; some decisions need
ALL of them - which frames are a burst, and where each sits in the batch's
ranking. The aggregator does that once the batch counter reaches the total, and
is idempotent so a double trigger is harmless.
"""
