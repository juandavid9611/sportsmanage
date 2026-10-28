"""Test support: make the whole suite run on a clean machine with NO AWS account.

pytest imports this file before any test module, so everything below runs before the
application modules are imported. Nothing here changes production behaviour.

Why it is needed (each point breaks a plain `pytest` on a machine without AWS set up):

1. `repositories/ddb_session.py` and `di.py` create boto3 clients/resources at import time.
   boto3 raises NoRegionError when no region is configured, so we set one.
2. Fake credentials are forced so a test can never reach real AWS by accident, even if the
   developer has real keys or an AWS_PROFILE exported. Tests that need DynamoDB/S3 use moto.
3. `auth.py` downloads the Cognito JWKS over the network when it is imported. We import it
   once here with `requests.get` stubbed (empty key set), so no network is needed.
   `load_dotenv` is stubbed during that import so a developer's real `api/.env` is not loaded.
"""
import os
import sys
from unittest import mock

for _name in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
    os.environ.pop(_name, None)

os.environ.update(
    {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_DEFAULT_REGION": "us-west-2",
        "AWS_REGION": "us-west-2",
        # do not read ~/.aws and do not try the EC2 metadata endpoint
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_EC2_METADATA_DISABLED": "true",
    }
)
os.environ.setdefault("USER_POOL_ID", "us-west-2_testpool")
os.environ.setdefault("USER_POOL_API_CLIENT_ID", "test-client")

if "auth" not in sys.modules:
    with mock.patch("requests.get") as _get, mock.patch("dotenv.load_dotenv"):
        _get.return_value.json.return_value = {"keys": []}
        import auth  # noqa: F401  (downloads the JWKS at import time: stubbed above)
