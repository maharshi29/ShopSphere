# Deployment runbook

No infrastructure was provisioned. Public commercial deployment requires a separate review. Use the Docker configuration only on a trusted development machine.

## Student demonstration

The lowest-risk demonstration is a local screen share. For a temporary private AWS lab, estimate costs first, use a small EC2 instance with encrypted EBS and Session Manager port forwarding, and run only the base Compose services. Keep the host firewall closed to public traffic. Use synthetic data and Mailpit. Limit the test duration and review disk, address, snapshot, transfer and logging charges.

## Proposed managed architecture

The manual deployment job stays disabled until an administrator sets the repository variable `ENABLE_ECS_DEMO` to `true`. Configure the environment restrictions and OIDC trust policy below before opting in.

```mermaid
flowchart TD
 User[HTTPS] --> ALB[ALB with ACM]
 ALB --> API[ECS API replicas]
 API --> RDS[(Private RDS PostgreSQL)]
 API --> Redis[Managed Redis]
 API --> S3[Private media bucket]
 Redis --> Worker[ECS workers]
 Beat[Single scheduler] --> Redis
 Worker --> RDS
 API --> CW[CloudWatch]
 Worker --> CW
 SM[Secrets Manager] --> API
 SM --> Worker
```

1. Use separate accounts or environments. Protect the approved-demo GitHub environment with required reviewers and main-branch restrictions. Set AWS_REGION, ECR_URI, TASK_FAMILY, SERVICE and CLUSTER as environment variables. DEPLOY_ROLE is an OIDC role ARN scoped to that environment, repository, ECS service and permitted task roles. Provision ECR, networking, task definition with an api container and ECS service beforehand.
2. Run CI on the exact commit. Review dependencies and image scans. Configure secrets and the variables listed in .env.example. For S3 use BUCKET with task-role access restricted to the media prefix and region. Production mode uses the SDK chain when STORAGE_URL is empty. Require DB TLS and certificate verification at the driver or proxy before external use. Use rediss for managed Redis. Replace local SMTP with approved TLS credentials. Never use the seed or publish Mailpit, Redis, database ports, docs or dashboards.
3. Capture and restore-test a snapshot. Run a one-off migration task using the reviewed image and alembic upgrade head before shifting traffic. Use additive schema changes first. Deploy readers and writers compatible with both versions. Delay column removal until rollback is no longer needed.
4. The manual workflow builds an API image tagged by commit and updates an existing ECS service. It does not run migrations or roll out Beat or workers. Coordinate compatible worker images separately. Confirm health, request latency, database load, outbox lag and synthetic checkout on an isolated demo. Save the previous task revision.
5. Roll back the service to the previous task ARN if health checks or balance checks regress. Keep additive database changes. Use point-in-time recovery into a new cluster for data damage. Pause consumers, reconcile payments and test before routing writes. Never use the initial downgrade against valuable data.
6. After a student demonstration scale tasks to zero, remove test services, load balancers, NAT gateways, public IPs, volumes and disposable databases. Retain only approved backups. Empty versioned buckets carefully, expire unused images and check billing again.

```mermaid
flowchart TD
 Push[Commit or PR] --> Lock[Install frozen environment]
 Lock --> Checks[Lint, types and migrations]
 Checks --> Test[Tests and audit]
 Test --> Build[Build and smoke]
 Build --> Review[Human review of exact release]
 Review --> Manual[Manual workflow and environment approval]
 Manual --> ECR[Push image] --> ECS[Update API service]
```

The review step is an operator responsibility. Configure GitHub protections explicitly. The workflow alone cannot enforce review without those settings.
