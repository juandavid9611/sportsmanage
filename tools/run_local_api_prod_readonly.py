"""Run the LOCAL jmanage-api against PROD data, read-only.

Usage (from the api/ folder of the monorepo, with the API venv active):
  cd api && source .venv/bin/activate
  python ../tools/run_local_api_prod_readonly.py
  LOCAL_API_ALLOW_WRITES=1 python ../tools/run_local_api_prod_readonly.py   # writes go to PROD, be sure

What it does:
- Reads the prod Lambda's environment (read-only lambda:GetFunctionConfiguration) and keeps ONLY
  table names, GSI names, Cognito pool ids and the bucket name. Notification secrets (Slack,
  Courier, OneSignal) are deliberately NOT copied, so a local run can never message anyone.
- Uses your normal AWS credentials (default boto3 chain) to reach prod DynamoDB/S3.
- By default blocks every non-GET request (POST/PUT/PATCH/DELETE) with a 403, so the app cannot
  change prod data. Auth (Cognito JWT) is unchanged: log in with your real prod account.
- Prints names only, never values.
"""
import os
import re
import sys

import boto3

REGION = "us-west-2"
FUNCTION = os.getenv("LOCAL_API_SOURCE_FUNCTION", "jmanage-api-prod")
KEEP = re.compile(r"(_TABLE_NAME|_GSI|^BUCKET_NAME|^USER_POOL_ID|^USER_POOL_API_CLIENT_ID|^ACCOUNT_ID)$")
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def load_env():
    cfg = boto3.client("lambda", region_name=REGION).get_function_configuration(FunctionName=FUNCTION)
    env = cfg.get("Environment", {}).get("Variables", {})
    kept = {k: v for k, v in env.items() if KEEP.search(k)}
    for k, v in kept.items():
        os.environ[k] = v
    # The app refuses to build its notification senders without these. Inert placeholders: real
    # sends fail authentication (and writes are blocked anyway); Slack points at a dead local port.
    for k in ("COURIER_AUTH_TOKEN", "COURIER_TOURNAMENTS_AUTH_TOKEN", "ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY"):
        os.environ.setdefault(k, "local-disabled")
    os.environ.setdefault("SLACK_WEBHOOK_URL", "http://127.0.0.1:9/disabled")
    os.environ.setdefault("AWS_REGION", REGION)
    os.environ.setdefault("AWS_DEFAULT_REGION", REGION)
    os.environ["ENV"] = "local"
    os.environ["LOG_LEVEL"] = os.getenv("LOG_LEVEL", "INFO")
    print(f"loaded {len(kept)} settings from {FUNCTION}: {', '.join(sorted(kept))}")
    dropped = sorted(k for k in env if k not in kept)
    print(f"not copied ({len(dropped)}): {', '.join(dropped)}")


class ReadOnlyGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in WRITE_METHODS:
            body = b'{"detail":"Blocked: local API is running read-only against PROD data."}'
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def main():
    load_env()
    sys.path.insert(0, os.getcwd())
    from starlette.middleware import Middleware

    import app as app_module  # imported after env is set: di.py reads table names at import time

    allow_writes = os.getenv("LOCAL_API_ALLOW_WRITES") == "1"
    if allow_writes:
        print("!!! WRITES ENABLED: requests will modify PROD data")
    else:
        # appended = innermost, so CORS headers still wrap the 403 and the browser can read it
        app_module.app.user_middleware.append(Middleware(ReadOnlyGuard))
        print("read-only guard ON: POST/PUT/PATCH/DELETE return 403")

    import uvicorn

    uvicorn.run(app_module.app, host="127.0.0.1", port=int(os.getenv("PORT", "8085")), access_log=False)


if __name__ == "__main__":
    main()
