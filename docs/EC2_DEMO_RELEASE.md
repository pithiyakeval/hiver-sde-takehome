# AWS EC2 synthetic demo release plan

Status: **prepared, not deployed**. This plan supersedes the earlier ECS sketch in `aws-deployment.md`. It runs Next.js, FastAPI, PostgreSQL and Caddy on one EC2 host using `compose.ec2.yaml`. Only Caddy publishes host ports; the API and database stay on the container network. All cases and policy data remain fictional. Bedrock is disabled (`DEMO_MODE=true`). This is a portfolio staging deployment, not production qualification.

## Cost boundary: Mumbai (`ap-south-1`)

AWS Price List API checked 2026-12-30: Linux `t4g.small` **$0.0112/hour**, gp3 EBS **$0.0912/GB-month**. AWS VPC lists public IPv4 at **$0.005/hour**. At 730 running hours with a 20 GB gp3 volume, the base is about **$13.65/month** ($8.18 compute + $1.82 storage + $3.65 IPv4), **before tax, snapshots and data transfer**. It can exceed the requested roughly $15 total cap. Stopping the instance when the demo is idle reduces compute and non-Elastic public IPv4 hours, while EBS continues to bill. At 365 running hours, the same base is about **$7.74 before tax and extras**. Do not create an Elastic IP unless its idle cost is included. Do not assume AWS credits or free-tier eligibility.

`t4g.small` has 2 GiB RAM and Arm64. Capacity for the containers and on-instance image builds has **not** been measured. Build failure or memory pressure is a release blocker; do not silently resize above the budget. T4g unlimited CPU credits can also add charges under sustained load. No NAT gateway, load balancer, RDS or Route 53 hosted zone is proposed.

## DNS and HTTPS

Use a user-controlled free subdomain such as `<chosen-name>.duckdns.org`. The account owner creates it at DuckDNS and points its A record to the instance's current public IPv4 address. Set `HIVER_DOMAIN` to that exact hostname in `.env.ec2`. Allow ports 80 and 443 so Caddy can obtain and renew a public certificate. Do not open 8000, 3000, 5432 or 22. A stopped instance can receive a different public IP on restart; update DuckDNS before expecting HTTPS to work again. Never share the DuckDNS account token in chat or the repository.

## Instance and access

- One encrypted 20 GB gp3 root EBS volume; a supported Arm64 image with Docker Engine and Compose v2. Use an instance profile for SSM Session Manager and no inbound SSH. Require IMDSv2 and hop limit 2 for containers.
- Use temporary least-privilege deployment access to create and manage only the reviewed instance, EBS volume, security group and SSM role/profile. Never use the AWS root profile for routine provisioning. No delegated deployment access has been supplied yet.
- Keep `.env.ec2` only on the host with mode `0600`; `.env.ec2.example` lists required names. Use random URL-safe hex for `POSTGRES_PASSWORD` so the interpolated database URL remains valid. `API_KEY` and `SESSION_SECRET` must be random and at least 32 characters. `OPERATOR_KEYS_JSON` stores only a SHA-256 token digest, role, workspace and expiry; the raw operator token stays private.
- Use a checked commit SHA or immutable image digests for each release. Back up the demo database volume before replacing the host. This single host is not highly available.

## Release sequence

1. Create the DuckDNS subdomain and provide its hostname. Confirm delegated AWS access and the full budget including tax. Inspect existing VPC, quotas, IPv4 and billing state before changing anything.
2. Validate Arm64 Docker builds and runtime memory. GitHub CI currently builds/scans x86 images; this does not prove Arm64. Check `docker compose --env-file .env.ec2 -f compose.ec2.yaml config --quiet` without printing secrets.
3. Launch the reviewed instance and security group; attach the SSM profile. Install Docker/Compose and copy the tested commit. Create `.env.ec2` with mode `0600`, then run `docker compose --env-file .env.ec2 -f compose.ec2.yaml up -d --build`. The migration job must finish successfully before the API starts.
4. Verify DNS, Caddy HTTPS, `/api/status`, named-operator login, synthetic analysis, escalation and review. Run `scripts/smoke_deployment.py` against the live demo and test a restart. Record memory, latency and cost. Keep all drafts in human review; do not send them.
5. Stop the instance when idle if needed to stay within budget. Update DuckDNS on restart and verify HTTPS again. Delete the instance and volume after the demo when no longer needed.

## Later Bedrock phase

The previous three-call GPT OSS 20B smoke authorization is exhausted and its IAM user/policy were removed. Bedrock failed all three cases, including one truncation. Do not turn on Bedrock in this EC2 demo. A future phase needs an EC2 role scoped to the approved model and region, new priced inference approval, a fresh independently labelled holdout, safe-draft results and latency/cost gates. No automatic sends are approved.
