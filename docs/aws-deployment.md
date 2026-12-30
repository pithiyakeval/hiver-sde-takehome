# AWS deployment plan

This earlier ECS sketch is superseded by [EC2_DEMO_RELEASE.md](EC2_DEMO_RELEASE.md) for the approved low-cost synthetic portfolio direction. No AWS deployment has been made.

The API is packaged as a single container for ECS Fargate. Use an Application Load Balancer with HTTPS, an RDS PostgreSQL instance in private subnets, and Secrets Manager for `DATABASE_URL` and `API_KEY`. Keep the ECS task in private subnets with outbound access to its Ollama service. Do not expose Ollama or RDS publicly.

The Next.js interface in `frontend/` is a second ECS service. Build its image from `frontend/Dockerfile`, set `API_BASE_URL` to the API's private service URL, and inject `API_KEY` from Secrets Manager. Expose only the Next.js service through the public load balancer. Protect it with an identity aware access layer because its server routes can analyze and change cases. Keep the FastAPI target private.

## Required inputs

- An AWS account, region, DNS name and TLS certificate.
- A PostgreSQL database URL (`postgresql+psycopg://...`) and a random `API_KEY` of at least 32 characters.
- A reachable Ollama endpoint serving `ministral-3:3b`, or a deliberate replacement of the model provider. This repository does not provision Ollama.
- `data/processed/retrieval_pairs_safe.csv` from the original data processing workflow. It is excluded from the repository. Mount it read-only at `/srv/app/data/processed/retrieval_pairs_safe.csv` using EFS or copy it into a private image build. Do not upload customer data without permission and an appropriate retention policy.

## Build and release

1. Build the image with `docker build -t hiver-api .` and push an immutable version tag to private ECR.
2. Create an ECS task definition with at least 2 GiB memory to start, port 8000, one worker, `ENVIRONMENT=production`, `OLLAMA_HOST`, `OLLAMA_MODEL`, and `RETRIEVAL_DATA_PATH`. Inject database and API secrets from Secrets Manager. Adjust memory after measuring the retrieval corpus.
3. Mount the corpus read-only. Configure the task security group for inbound port 8000 from the load balancer only, and outbound access to RDS and Ollama.
4. Run `alembic upgrade head` as a one-off ECS task using the same image, secrets, and VPC before rolling out the API. Keep migrations separate from replica startup.
5. Set the API target group health check to `/ready` on port 8000. `/health` is a process liveness endpoint. The UI target group uses `/` on port 3000. Route HTTPS to the UI service and redirect HTTP to HTTPS.
6. Send container logs to CloudWatch with a retention period. Alert on unhealthy targets, HTTP 5xx, task restarts, database capacity, and Ollama failures. Back up RDS and test restore.

The app requires `X-API-Key` on all endpoints except `/health` and `/ready` when `API_KEY` is configured. The `/metrics` endpoint also requires the key; configure the scraper accordingly. For a public facing product, place an identity aware gateway in front of this API instead of distributing one shared key to end users.

The model endpoint is a separate capacity and availability dependency. Test its latency and concurrency before increasing ECS task count. The current evaluation results are development evidence; review generated replies with a human before enabling automated delivery.
