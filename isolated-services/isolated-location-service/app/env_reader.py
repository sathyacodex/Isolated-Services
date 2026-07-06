import os
from pathlib import Path

class Env:
    def __init__(self, env_file=".env"):
        self._store = {}
        self._load_env_file(env_file)

        # Override by real environment vars
        for key, value in os.environ.items():
            self._store[key] = self._parse(value)

    def _load_env_file(self, filename):
        path = Path(filename)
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
        Auto-type-convert .env values
        """
        lower = value.lower()

        # booleans
        if lower == "true":
            return True
        if lower == "false":
            return False

        # none/null
        if lower in ("none", "null"):
            return None

        # int
        if value.isdigit() or (value.startswith("-") and value[1:].isdigit()):
            return int(value)

        # float
        try:
            return float(value)
        except ValueError:
            pass

        # fallback to string
        return value

    def __getattr__(self, name):
        try:
            print(f"Accessing env var '{name}' with value '{self._store[name]}'")
            return self._store[name]
        except KeyError:
            raise AttributeError(f"Environment variable '{name}' not found")

    def get(self, key, default=None):
        # print(f"Getting env var '{key}' with default '{default}'")
        return self._store.get(key, default)


env = Env(Path(__file__).resolve().parents[1] / ".env")