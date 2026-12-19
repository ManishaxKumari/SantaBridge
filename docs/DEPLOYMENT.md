# Deploying SantaBridge to AWS

The production stack is:

| Piece | Service | Defined in |
| --- | --- | --- |
| API | FastAPI on **AWS Lambda** behind an **API Gateway** HTTP API | `template.yaml` (AWS SAM) |
| Data | **DynamoDB** table `SantaBridgeCore` (`PK`/`SK`, on-demand) | existing table, or `CreateTable=true` in `template.yaml` |
| Sign-in | **Cognito** user pool + public SPA app client (managed login, PKCE) | existing pool |
| Website | React SPA on **Amplify Hosting** | `amplify.yml`, `frontend/amplify-rewrites.json` |

Region throughout: `ap-south-1`.

## 0. Tools (one time)

Install the [AWS CLI](https://aws.amazon.com/cli/), the
[AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
and Docker Desktop (SAM builds the Lambda package inside a Linux container, so
compiled packages such as `pydantic-core` match Lambda rather than Windows).
Then sign in:

```powershell
aws configure sso
```

## 1. API: Lambda + API Gateway

From the repository root (the folder that holds `template.yaml`):

```powershell
sam build --use-container
```

```powershell
sam deploy --guided
```

Answer the prompts:

| Prompt | Value |
| --- | --- |
| Stack name | `santabridge-api` |
| Region | `ap-south-1` |
| CognitoUserPoolId | your pool ID (same as `VITE_COGNITO_USER_POOL_ID`) |
| CognitoAppClientId | your app client ID (same as `VITE_COGNITO_CLIENT_ID`) |
| TableName | `SantaBridgeCore` |
| CreateTable | `false` if the table already exists, else `true` |
| AllowedOrigins | `http://localhost:5173` for now; you add the Amplify URL in step 3 |
| Save arguments to samconfig.toml | `Y` |

When it finishes, copy the **ApiUrl** output, e.g.
`https://abc123.execute-api.ap-south-1.amazonaws.com`. Check it:

```powershell
Invoke-RestMethod https://abc123.execute-api.ap-south-1.amazonaws.com/health
```

The Lambda role can only read and write items in that one table. It needs no
Cognito permissions: the API only verifies tokens (public signing keys) and
calls Cognito's public sign-in operations.

## 2. Website: Amplify Hosting

1. Push the repository to GitHub.
2. Amplify console → **Create new app** → GitHub → pick the repo and branch.
   Tick **My app is a monorepo** and enter `frontend`. Amplify picks up
   `amplify.yml`.
3. **Environment variables** (App settings): set every variable listed at the
   top of `amplify.yml`. `VITE_API_BASE` is the ApiUrl from step 1, with no
   trailing slash. The redirect and logout URIs are the Amplify URL with a
   trailing slash, e.g. `https://main.d123abc.amplifyapp.com/`.
4. **Rewrites and redirects**: add the rule from
   `frontend/amplify-rewrites.json` (source pattern → `/index.html`, type
   `200 (Rewrite)`), or from PowerShell:

   ```powershell
   aws amplify update-app --app-id <APP_ID> --region ap-south-1 --custom-rules file://frontend/amplify-rewrites.json
   ```

   Without it, opening a link like `/events/evt_…` directly returns 404.
5. Redeploy the branch so the variables are baked into the build.

## 3. Connect the pieces

1. **Cognito** → your user pool → App client → **Login pages**: add the Amplify
   URL (with trailing slash) to *Allowed callback URLs* and *Allowed sign-out
   URLs*. Keep `http://localhost:5173/` for local development.
2. **CORS**: redeploy the API with the Amplify origin allowed:

   ```powershell
   sam deploy --parameter-overrides "AllowedOrigins=http://localhost:5173,https://main.d123abc.amplifyapp.com"
   ```

   Origins are exact matches: scheme + host, no trailing slash, no wildcards.

## 4. Smoke test

Open the Amplify URL, sign in, create an event, open the invite link in a
private window and join as a second account (a draw needs two people), add
wishlists, draw, reveal, unwrap. After the reveal, each giver's gift card should
show their recipient's wishlist.

## Local development against AWS

`backend/.env` (git-ignored) is loaded by `uvicorn --env-file backend/.env`.
To use the real table locally, add `STORAGE_BACKEND=dynamodb` and make sure your
AWS CLI session can reach the table. Keep secrets out of `backend/.env`: the
SAM build packages the `backend/` folder.

## Costs

Everything is pay-per-use: Lambda, HTTP API and on-demand DynamoDB cost
close to nothing at hackathon traffic; Amplify Hosting charges per build minute
and GB served; Cognito is free for the first 10,000 monthly active users on the
Lite tier. Delete the stack with `sam delete` when you're done (the table is
kept: `DeletionPolicy: Retain`).
