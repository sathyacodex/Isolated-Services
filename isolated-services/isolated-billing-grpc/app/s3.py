import os

import aioboto3


AWS_BUCKET_NAME = "dev-jobconnectz"
AWS_REGION = "eu-central-1"
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")

async def upload_to_s3(self, file_path, filename):
    session = aioboto3.Session()

    async with session.client(
        "s3",
        region_name=AWS_REGION,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY
    ) as s3:

        await s3.upload_file(
            file_path,
            AWS_BUCKET_NAME,
            filename,
        )

        return filename