# AWS deployment preparation

The backend is deployed in `ap-south-1` in CloudFormation stack
`santabridge-api` (`CREATE_COMPLETE`). The API URL is
`https://4nhvfldfhd.execute-api.ap-south-1.amazonaws.com`. The approved private
SAM artifact bucket is `santabridge-sam-artifacts-367429572487-ap-south-1`.
The API stack reuses the existing Cognito pool and
the existing `SantaBridgeCore` and `SantaBridgePrivate` tables. The SAM
template does not declare DynamoDB table resources, so it cannot create or
replace those tables.

## Deployment shape

```mermaid
flowchart LR
  Browser[React SPA on Amplify] -->|HTTPS + Cognito access token| HttpApi[API Gateway HTTP API]
  HttpApi --> ApiLambda[FastAPI Lambda + Mangum]
  ApiLambda --> Core[(Existing SantaBridgeCore)]
  ApiLambda --> Private[(Existing SantaBridgePrivate)]
  Cognito[Existing Cognito User Pool] -. JWT issuer .-> ApiLambda
  ApiLambda --> Scheduler[EventBridge Scheduler]
  Scheduler --> DeadlineLambda[Deadline milestone Lambda]
  DeadlineLambda --> Core
```

The FastAPI app verifies Cognito JWTs itself. API Gateway provides HTTPS,
throttling, and CORS; JWT verification continues in the application so the
current Cognito access-token `client_id` validation remains in force.

## Runtime configuration

SAM injects these settings into Lambda; credentials are provided by each
Lambda execution role and are never configured in application environment
variables.

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_DEBUG` | `false` |
| `STORAGE_BACKEND` | `dynamodb` |
| `DYNAMODB_TABLE_NAME` | `SantaBridgeCore` |
| `DYNAMODB_PRIVATE_TABLE_NAME` | `SantaBridgePrivate` |
| `COGNITO_USER_POOL_ID` | Existing pool ID in `ap-south-1` |
| `COGNITO_APP_CLIENT_ID` | Existing public app client ID; no secret |
| `CORS_ALLOWED_ORIGINS` | Exact comma-separated Amplify origins, no trailing slash |
| `DEADLINE_FUNCTION_ARN` | Stack output/reference for deadline Lambda |
| `SCHEDULER_TARGET_ROLE_ARN` | Stack role assumed by EventBridge Scheduler |
| `AWS_REGION` | Supplied by Lambda runtime (`ap-south-1`) |

The frontend build uses `VITE_API_BASE`, `VITE_COGNITO_REGION`,
`VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`,
`VITE_COGNITO_DOMAIN`, `VITE_COGNITO_AUTHORITY`,
`VITE_COGNITO_REDIRECT_URI`, and `VITE_COGNITO_LOGOUT_URI`. These are public
configuration values, not secrets.
Do not put AWS access keys, Cognito client secrets, or private API keys in
Amplify frontend variables.

## IAM permissions

The exact runtime policies are in [`template.yaml`](../template.yaml). SAM
creates the following roles:

| Role | Required permissions |
| --- | --- |
| API Lambda execution role | `GetItem`, `PutItem`, `UpdateItem`, `DeleteItem`, `Query`, `BatchWriteItem`, `TransactGetItems`, and `TransactWriteItems` on `SantaBridgeCore`; the same except `BatchWriteItem` on `SantaBridgePrivate`; `scheduler:CreateSchedule` only for `default/santabridge-*`; `iam:PassRole` only for the deadline target role and only to `scheduler.amazonaws.com`; standard CloudWatch Logs writes |
| Deadline Lambda execution role | `GetItem` and conditional `PutItem` on `SantaBridgeCore`; standard CloudWatch Logs writes |
| EventBridge Scheduler target role | `lambda:InvokeFunction` on only the deadline Lambda; trust is limited to `scheduler.amazonaws.com` |

There is no Cognito administration permission. JWT verification uses public
JWKS; Cognito client authentication is performed by the SPA. No table scan,
GSI, KMS administration, or wildcard DynamoDB permission is granted.

The identity that deploys the CloudFormation stack needs a separate operator
policy for CloudFormation, Lambda, API Gateway v2, IAM role/policy creation,
EventBridge Scheduler, and CloudWatch Logs. That policy is account-specific and
should be issued by the account administrator; do not grant the application
runtime role deployment privileges.

## EventBridge deadline behavior

Newly created events schedule one-time UTC EventBridge Scheduler invocations
for future join and wishlist deadlines, with Scheduler's minute-level timing
and a one-minute grace after the deadline. The deadline Lambda validates the
event ID, deadline kind, and exact stored deadline, then writes an
`EVENT_DEADLINE_MILESTONE` row at `PK=EVENT#{event_id}` and
`SK=DEADLINE#{JOIN|WISHLIST}` with an `attribute_not_exists(PK)` condition.
Duplicate delivery returns `already_processed`; stale schedules and missing
events do not create a marker. Completed schedules are deleted by Scheduler.
Schedules are created before the event write. If a later event write fails,
the orphan schedule safely no-ops when its deadline arrives and deletes itself
after completion.

This is intentionally an idempotent milestone hook, not an automatic event
closure or draw. Join and wishlist APIs already enforce their deadlines on
every request. The event must remain open after its join deadline so its
organizer can generate a draw; changing event status at that deadline would
break the current draw contract. No email/push notification or automatic draw
is triggered. Existing events created before deployment do not receive
schedules retroactively; their request-time deadline validation remains
effective.

## Prepare and deploy

Prerequisites: AWS CLI v2 with an active profile/session, AWS SAM CLI, Docker
Desktop for a Linux-compatible build, and operator permission to create the
stack resources.

From a terminal at the repository root:

```powershell
python scripts/prepare_deployment.py
```

This validates and builds the Lambda package locally; it does not deploy AWS
resources. Preview the current backend parameters first:

```powershell
python scripts/deploy_sam.py `
  --pool-id 'ap-south-1_your-existing-pool-id' `
  --client-id 'your-existing-public-client-id' `
  --allowed-origin 'http://localhost:5173' `
  --expected-account-id '367429572487' `
  --profile 'AnirbanBanerjee'
```

After review, prepare the CloudFormation change set (this uploads the package
to S3 but does not execute the change set):

```powershell
python scripts/deploy_sam.py `
  --pool-id 'ap-south-1_your-existing-pool-id' `
  --client-id 'your-existing-public-client-id' `
  --allowed-origin 'http://localhost:5173' `
  --expected-account-id '367429572487' `
  --profile 'AnirbanBanerjee' `
  --prepare-change-set
```

The script verifies the active AWS account and checks both existing DynamoDB
tables have string `PK`/`SK` keys before AWS operations. It uses the existing
private bucket `santabridge-sam-artifacts-367429572487-ap-south-1`, which has
all four S3 public-access blocks and default SSE-S3 AES256 encryption. No
managed SAM bucket is created. The deploy identity needs read-only
`sts:GetCallerIdentity` and
`dynamodb:DescribeTable` access for preflight, in addition to its
CloudFormation/SAM deployment permissions. `--prepare-change-set` runs SAM
with `--no-execute-changeset`; it cannot execute infrastructure changes. To
execute a specific reviewed change set after separate approval, use
`--execute-change-set --change-set-name <reviewed ARN>`. Both operations target
`ap-south-1` and name the existing tables explicitly.

The executed change set was
`arn:aws:cloudformation:ap-south-1:367429572487:changeSet/samcli-deploy1797777834/f8f743d7-0d49-4443-b854-c93f61e279c0`.
It completed with 11 additions and no modifications or replacements: API
Gateway HTTP API and stage, API and deadline Lambda functions, three
Lambda-related IAM roles, two Lambda invoke permissions, and two CloudWatch
log groups. It did not add DynamoDB or Cognito resources. Live checks confirmed
`/health` returns 200, OpenAPI is reachable, and protected identity, profile,
contact, address, and assignment routes return 401 without a bearer token.
Uniquely tagged put/read/delete checks passed in both existing DynamoDB tables
and removed only their test items. Authenticated API success-path checks
require a Cognito session and remain pending. The API currently allows
`http://localhost:5173` only; update CORS with a new reviewed stack change set
before using the hosted frontend.

## AWS Console steps

### Cognito

1. Open Cognito in **Asia Pacific (Mumbai), `ap-south-1`** and select the
   existing user pool and app client.
2. Add the final Amplify branch URL with trailing slash to both allowed callback
   and sign-out URL lists. Keep localhost entries only if local development is
   still needed.
3. Keep the current email/password, email verification, and authorization-code
   + PKCE configuration. The SPA client remains public and has no secret.

### API stack

1. Run the preparation script locally and inspect `.aws-sam/build/template.yaml`.
2. Review the CloudFormation change set before execution. Confirm that it only
   adds API Gateway/Lambda/Scheduler/IAM/logging resources and does not propose
   modifying either DynamoDB table or the Cognito pool.
3. The deployed stack uses `ap-south-1`, `SantaBridgeCore`,
   `SantaBridgePrivate`, and the existing pool/client. Its current CORS origin
   is localhost only because no Amplify app exists yet; update it to the final
   Amplify origin through a reviewed stack update before production use.
4. The deployed API URL is
   `https://4nhvfldfhd.execute-api.ap-south-1.amazonaws.com`. Verify
   `GET {ApiUrl}/health` and a Cognito-authenticated route after configuring
   the frontend.

### Amplify Hosting

1. In AWS Amplify, choose **Create new app → GitHub**, select the repository and
   branch, and set the monorepo app root to `frontend`. The root `amplify.yml`
   installs with `npm ci` and builds the SPA.
2. Set the eight `VITE_*` values listed above. Use the deployed `ApiUrl` as
   `VITE_API_BASE` without a trailing slash. Set redirect and logout URIs to
   the Amplify branch URL with trailing slashes.
3. Add the exact Amplify origin to Cognito callback/logout URLs and to the
   `AllowedOrigins` deployment parameter; no wildcard origin is accepted.
4. Under **Hosting → Rewrites and redirects**, add the JSON rule from
   [`frontend/amplify-rewrites.json`](../frontend/amplify-rewrites.json) as a
   `200 (Rewrite)` to `/index.html`, so direct SPA routes resolve after reload.
5. Deploy the branch, then verify sign-in, profile/address calls, event
   creation, invitation join, wishlist, draw, reveal, and assignment access.

## Verification and limitations

Preparation/build and local automated tests can be run before deployment.
Live API Gateway, Lambda, Scheduler, and Amplify verification requires an
approved deployment and was not performed by this preparation task. A
successful local build is not evidence of production readiness. Deadline
schedule creation is per new event; failures surface during event creation
rather than silently returning a created event without schedules. The
milestone handler does not send notifications, close an event, or run a draw.
