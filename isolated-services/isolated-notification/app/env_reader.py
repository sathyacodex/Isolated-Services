import os
import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError


class Env:
    def __init__(self, env_file=".env"):
        self._store = {}

        # Detect environment EARLY (from OS env only)
        environment = os.environ.get("ENVIRONMENT", "development").lower()

        # -------------------------------------------------------
        # 1. Load from local .env ONLY in development mode
        # -------------------------------------------------------
        if environment == "development":
            self._load_env_file(env_file)

        # -------------------------------------------------------
        # 2.0. Load from AWS Secrets Manager (development only)
        # Secret name + region are read from env/.env
        # -------------------------------------------------------
        secret_name = (
            self._store.get("AWS_SECRET_NAME")
            or os.environ.get("AWS_SECRET_NAME")
        )
        region_name = (
            self._store.get("AWS_REGION")
            or os.environ.get("AWS_REGION")
            or "eu-central-1"
        )

        # -------------------------------------------------------
        # 2. Load from AWS Secrets Manager ONLY in development
        # -------------------------------------------------------
        if environment == "development" and secret_name:
            self._load_from_secrets_manager(secret_name, region_name)

        # -------------------------------------------------------
        # 3. ALWAYS override with actual OS env (docker/k8s)
        # Ignore empty values so secrets are not overwritten in dev
        # -------------------------------------------------------
        for key, value in os.environ.items():
            if value not in ("", None):
                self._store[key] = self._parse(value)

        # -------------------------------------------------------
        # 4. Dump final merged environment for debugging
        # -------------------------------------------------------
        # self.dump()

    def _load_from_secrets_manager(self, secret_name, region_name):
        """Fetch and parse secrets from AWS Secrets Manager."""
        try:
            client = boto3.client("secretsmanager", region_name=region_name)
            response = client.get_secret_value(SecretId=secret_name)
            secret_string = response.get("SecretString")

            if secret_string:
                data = json.loads(secret_string)

                for key, value in data.items():
                    self._store[key] = self._parse(value)

        except ClientError as e:
            print(f"[WARN] Failed to load Secrets Manager ({secret_name}): {str(e)}")

    def _load_env_file(self, filename):
        path = Path(filename)
        if not path.exists():
            print(f"[WARN] .env file not found at {path}")
            return

        with path.open() as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)
                self._store[key.strip()] = self._parse(
                    value.strip().strip('"').strip("'")
                )

    def _parse(self, value: str):
        """Auto-type-convert values."""
        if not isinstance(value, str):
            return value

        lower = value.lower()

        if lower == "true":
            return True
        if lower == "false":
            return False
        if lower in ("none", "null"):
            return None
        if value.isdigit() or (value.startswith("-") and value[1:].isdigit()):
            return int(value)

        try:
            return float(value)
        except ValueError:
            return value

    def get(self, key, default=None):
        return self._store.get(key, default)

    def __getattr__(self, name):
        """Enable attribute-style access (env.POSTGRES_DB)"""
        if name in self._store:
            return self._store[name]
        raise AttributeError(f"Environment variable '{name}' not found")


# ------------------------------------------------------
# GLOBAL env instance
# ------------------------------------------------------
env = Env(
    env_file=Path(__file__).resolve().parents[1] / ".env"
)