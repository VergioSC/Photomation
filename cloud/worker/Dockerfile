# The worker image: the SQS-poller (Fargate) variant.
#
# Same base and dependencies as the web image, plus the AWS SDK, so a photo is
# scored by the identical code in the cloud and on a laptop. CPU only - no GPU,
# no CUDA layers - which keeps the image small and the cold start short.
#
# The Lambda variant uses the same code with a Lambda base image and the
# lambda_handler entrypoint; this Dockerfile is the container/Fargate one.

FROM python:3.14-slim

WORKDIR /app

# Core scoring deps, the AWS SDK, and (optionally) the ML scorer. requirements
# -ml.txt is included so a worker can run the subject-aware scorer too; drop it
# for a classical-only worker to shave the image down.
COPY requirements.txt requirements-aws.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-aws.txt -r requirements-ml.txt

# Only what the worker needs: the pure scorer, the cloud package, and cull's
# loaders. Not the Flask app or templates.
COPY scoring.py cull.py exif.py ./
COPY ml ./ml
COPY cloud ./cloud

# The scorer core imports cull/scoring from the repo root, which is /app here.
ENV PYTHONUNBUFFERED=1

# Long-poll the work queue until SIGTERM. Fargate sends SIGTERM on scale-in, and
# the poller finishes its current message before exiting, so scaling down never
# drops a photo.
CMD ["python", "-m", "cloud.worker.sqs_poller"]
