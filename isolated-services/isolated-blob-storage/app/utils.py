import re
import unicodedata
from datetime import datetime

def normalize_filename(key: str) -> str:
    """
    Normalize S3 object keys (filenames):
    - Remove accents (normalize unicode)
    - Replace spaces with hyphens
    - Keep only safe chars [a-zA-Z0-9.-]
    - Lowercase
    - Append unix timestamp before extension
    """
    # Remove accents
    nfkd = unicodedata.normalize("NFKD", key).encode("ascii", "ignore").decode("ascii")

    # Replace spaces with hyphens
    nfkd = nfkd.replace(" ", "-")

    # Keep only safe chars
    nfkd = re.sub(r"[^a-zA-Z0-9-.]", "", nfkd)

    # Lowercase
    nfkd = nfkd.lower()

    # Split filename and extension safely
    if "." in nfkd:
        name, ext = nfkd.rsplit(".", 1)
        timestamp = int(datetime.now().timestamp())
        return f"{name}-{timestamp}.{ext}"
    else:
        # No extension
        timestamp = int(datetime.now().timestamp())
        return f"{nfkd}-{timestamp}"