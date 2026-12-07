# AWS deployment notes

This directory contains an **optional** AWS SAM template for packaging DocketBridge as a
container-image Lambda behind an HTTP API. The local project does not require AWS.

## What is real

- `Dockerfile.lambda` builds a Lambda-compatible image.
- `app/lambda_handler.py` adapts the FastAPI app with Mangum (`lifespan="off"`).
- `aws/template.yaml` defines the function, HTTP API events, a Secrets Manager secret,
  and a least-privilege `secretsmanager:GetSecretValue` policy scoped to that secret.

## What is design-only

- The Lambda cannot reach a portal running on your laptop at `127.0.0.1:9000`. A real
  deployment must point `DOCKETBRIDGE_MOCK_PORTAL_URL` / `DOCKETBRIDGE_GST_PORTAL_URL`
  at a reachable synthetic portal or an approved internal adapter endpoint.
- `DOCKETBRIDGE_LOAD_AWS_SECRETS` is reserved for a future loader. The current code does
  not fetch secrets at runtime; set credentials through environment variables or inject
  them through your deployment platform.
- SQLite at `/tmp/docketbridge.db` is not durable across Lambda cold starts. Use RDS,
  Aurora Serverless, or DynamoDB for production evidence storage.
- API Gateway/Lambda is not the right place to execute browser automation. Replay and PDF
  generation are CPU-bound; use a queue plus a worker for real workloads.

## Build and deploy

```powershell
sam build --template aws/template.yaml --build-image
sam deploy --guided --template aws/template.yaml
```

Delete the stack when finished:

```powershell
sam delete --stack-name <stack-name>
```

## Before any real deployment

1. Replace synthetic credentials with Secrets Manager references.
2. Add authentication and authorization in front of every route.
3. Restrict `DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS` to approved hosts.
4. Move evidence storage to a durable database with encryption and retention rules.
5. Confirm you have written authorization for every portal you integrate with, and never
   bypass CAPTCHA, MFA, rate limits, or access controls.
