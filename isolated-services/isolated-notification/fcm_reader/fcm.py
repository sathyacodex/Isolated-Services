import json
import os
from pathlib import Path
from app.env_reader import env

FCM_JSON_PATH = "/tmp/fcm_service_account.json"


def write_fcm_json() -> str:
    """
    Create FCM service-account JSON from ENV at runtime.
    File is created inside container, not repo.
    """
    private_key = env.FCM_PRIVATE_KEY
    if not private_key:
        raise RuntimeError("FCM_PRIVATE_KEY is missing")

    private_key = private_key.replace("\\n", "\n")

    fcm_data = {
        "type": env.FCM_TYPE,
        "project_id": env.FCM_PROJECT_ID,
        "private_key_id": env.FCM_PRIVATE_KEY_ID,
        "private_key": private_key,
        "client_email": env.FCM_CLIENT_EMAIL,
        "client_id": env.FCM_CLIENT_ID,
        "auth_uri": env.FCM_AUTH_URI,
        "token_uri": env.FCM_TOKEN_URI,
        "auth_provider_x509_cert_url": env.FCM_AUTH_PROVIDER_X509_CERT_URL,
        "client_x509_cert_url": env.FCM_CLIENT_X509_CERT_URL,
        "universe_domain": env.FCM_UNIVERSE_DOMAIN,
    }

    path = Path(FCM_JSON_PATH)
    path.write_text(json.dumps(fcm_data), encoding="utf-8")

    # Lock permissions (best practice)
    os.chmod(path, 0o600)

    return str(path)
