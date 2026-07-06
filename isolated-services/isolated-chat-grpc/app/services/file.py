# import aiofiles
import aioboto3
import tempfile
import os
from generated import file_pb2
from generated import file_pb2_grpc
from base_logger import log_handler as logger

class FileService(file_pb2_grpc.FileServiceServicer):

    async def UploadStream(self, request_iterator, context):
        temp_file = tempfile.NamedTemporaryFile(delete=False)
        temp_path = temp_file.name
        filename = None

        try:
            async for chunk in request_iterator:
                if not filename:
                    filename = chunk.filename

                if chunk.chunk:
                    temp_file.write(chunk.chunk)

            temp_file.close()

            # Upload to S3
            s3_url = await self.upload_to_s3(temp_path, filename='users/'+filename)

            # Delete temp file
            os.remove(temp_path)

            return file_pb2.UploadStatus(
                file_url=s3_url,
                message="Upload successful"
            )

        except Exception as e:
            logger.exception(f"Error in UploadStream: {str(e)}")
            return file_pb2.UploadStatus(
                file_url="",
                message=f"Error: {str(e)}"
            )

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
