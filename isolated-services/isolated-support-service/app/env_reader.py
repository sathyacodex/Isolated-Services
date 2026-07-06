import os
from pathlib import Path

# import boto3
# from botocore.exceptions import ClientError


class Env:
    def __init__(self, env_file=".env", secret_name=None, region_name="eu-central-1"):
        print(Path(__file__), "fileeee11111")
        print(Path(__file__).resolve(), "fileeee22222")
        print(Path(__file__).resolve().parents[1], "fileeee33333")
        self._store = {}

        self._load_env_file(env_file)

        if secret_name and self.ENVIRONMENT == "development":
            self._load_from_secrets_manager(secret_name, region_name)

        # 3. Override with OS environment vars
        for key, value in os.environ.items():
            self._store[key] = self._parse(value)

        # def _load_from_secrets_manager(self, secret_name, region_name):
        """Fetch and parse secrets from AWS Secrets Manager."""
        # try:
        # client = boto3.client("secretsmanager", region_name=region_name)
        # response = client.get_secret_value(SecretId=secret_name)
        # secret_string = response.get("SecretString")

        #     if secret_string:
        #         data = json.loads(secret_string)

        #         for key, value in data.items():
        #             self._store[key] = self._parse(value)

        # except ClientError as e:
        #     print(f"[WARN] Failed to load Secrets Manager ({secret_name}): {str(e)}")

    def _load_env_file(self, filename):
        # path = Path(filename)
        path = Path("/app/.env")
        if not path.exists():
            return

        with path.open() as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")

                self._store[key] = self._parse(value)

    def _parse(self, value: str):
        """
        Auto-type-convert values.
        """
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
            pass

        return value

    def __getattr__(self, name):
        if name in self._store:
            return self._store[name]
        raise AttributeError(f"Environment variable '{name}' not found")

    def get(self, key, default=None):
        return self._store.get(key, default)


# Example usage:
env = Env(
    env_file=Path(__file__).resolve().parents[1] / ".env",
    # secret_name="",
)