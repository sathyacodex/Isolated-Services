import boto3
from fastapi import UploadFile, HTTPException
from app.env_reader import env
from io import BytesIO
from app.utils import normalize_filename
from typing import List, Dict, Any


class S3Uploader:
    def __init__(self):
        self.s3_client = boto3.client(
            "s3",
            aws_access_key_id=env.S3_ACCESS_KEY_ID,
            aws_secret_access_key=env.S3_SECRET_ACCESS_KEY,
            region_name=env.S3_REGION,
        )

    def generate_presigned_url(
        self,
        file_name: str,
        content_type: str,
        bucket_name: str,
        expiration: int = 3600,
    ):
        response = self.s3_client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": bucket_name,
                "Key": file_name,
                # "ContentType": content_type,
            },
            ExpiresIn=expiration,
        )
        file_url = (
            f"https://{env.S3_BUCKET}.s3.{env.S3_REGION}.amazonaws.com/{file_name}"
        )
        return {"presigned_url": file_url, "method": "PUT", "data": response}

    def initiate_multipart_upload(
        self,
        file_name: str,
        bucket_name: str,
    ):
        response = self.s3_client.create_multipart_upload(
            Bucket=bucket_name, Key=file_name
        )
        return response

    def complete_multipart_upload(
        self,
        file_name: str,
        upload_id: str,
        parts: list,
        bucket_name: str,
    ):
        response = self.s3_client.complete_multipart_upload(
            Bucket=bucket_name,
            Key=file_name,
            UploadId=upload_id,
            MultipartUpload={"Parts": parts},
        )
        file_url = (
            f"https://{env.S3_BUCKET}.s3.{env.S3_REGION}.amazonaws.com/{file_name}"
        )
        return {
            "message": "Upload completed successfully",
            "file_url": file_url,
            "data": response,
        }

    def abort_multipart_upload(
        self,
        key: str,
        upload_id: str,
        bucket_name: str,
    ):
        response = self.s3_client.abort_multipart_upload(
            Bucket=bucket_name,
            Key=key,
            UploadId=upload_id,
        )
        return response

    def check_file_exists(
        self,
        file_name: str,
        bucket_name: str,
    ):
        try:
            self.s3_client.head_object(Bucket=bucket_name, Key=file_name)
            return {"exists": True}
        except self.s3_client.exceptions.ClientError:
            return {"exists": False}

    async def migrate_copy(
        self,
        bucket_name: str,
        list_urls: List[str],
        target_path: str,
        target_bucket: str,
    ):
        try:
            results = {
                "successful": [],
                "failed": [],
                "skipped": [],
                "total_processed": 0,
            }

            # Verify target bucket exists and is accessible
            try:
                self.s3_client.head_bucket(Bucket=target_bucket)
            except self.s3_client.exceptions.ClientError as e:
                error_code = e.response["Error"]["Code"]
                if error_code == "404":
                    raise HTTPException(
                        status_code=400,
                        detail=f"Target bucket '{target_bucket}' not found",
                    )
                elif error_code == "403":
                    raise HTTPException(
                        status_code=400,
                        detail=f"Access denied to target bucket '{target_bucket}'",
                    )
                else:
                    raise HTTPException(
                        status_code=400, detail=f"Target bucket error: {str(e)}"
                    )

            for source_key in list_urls:
                try:
                    # Check if source object exists
                    try:
                        self.s3_client.head_object(Bucket=bucket_name, Key=source_key)
                    except self.s3_client.exceptions.ClientError:
                        results["failed"].append(
                            {"key": source_key, "error": "Source file not found"}
                        )
                        continue

                    # Check if target object already exists (skip if it does)
                    # try:
                    #     self.s3_client.head_object(
                    #         Bucket=target_bucket,
                    #         Key=target_path + normalize_filename(source_key.split("/")[-1]),
                    #     )
                    #     results["skipped"].append(source_key)
                    #     continue
                    # except self.s3_client.exceptions.ClientError:
                    #     pass  # Target doesn't exist, proceed with copy

                    # Perform the copy operation
                    copy_source = {"Bucket": bucket_name, "Key": source_key}
                    self.s3_client.copy_object(
                        CopySource=copy_source,
                        Bucket=target_bucket,
                        Key=target_path + normalize_filename(source_key.split("/")[-1]),
                        ACL="private",
                    )

                    results["successful"].append(
                        {
                            "old_path": source_key,
                            "new_path": target_path
                            + normalize_filename(source_key.split("/")[-1]),
                        }
                    )

                except Exception as e:
                    results["failed"].append({"key": source_key, "error": str(e)})

                results["total_processed"] += 1

            return results

        except HTTPException:
            raise
        except Exception as e:
            import traceback

            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"Migration error: {str(e)}")

    def delete_file(
        self,
        file_name: str,
        bucket_name: str,
    ):
        self.s3_client.delete_object(Bucket=bucket_name, Key=file_name)
        return {"message": "File deleted successfully"}

    def get_presigned_url(self, bucket_name, object_key, expiration=3600):
        # Generate a presigned URL to share the S3 object
        presigned_url = self.s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name, "Key": object_key},
            ExpiresIn=expiration,
        )
        print("Presigned URL:", presigned_url)
        return presigned_url

    async def upload_file_direct(
        self,
        file: UploadFile,
        bucket_name: str,
        file_path: str,
    ):
        # self.s3_client.upload_file(file, bucket_name, file_path)
        # Upload file to S3
        # response = self.s3_client.generate_presigned_url(
        #     "put_object",
        #     Params={
        #         "Bucket": bucket_name,
        #         "Key": file_path,
        #     },
        #     ExpiresIn=3600,
        # )
        try:
            filename = normalize_filename(file.filename)
            key = f"{file_path}/{filename}"
            file_content = await file.read()

            # Determine content type based on file extension
            content_type = "application/octet-stream"  # Default content type
            if file.filename.lower().endswith((".jpg", ".jpeg")):
                content_type = "image/jpeg"
            elif file.filename.lower().endswith(".png"):
                content_type = "image/png"
            elif file.filename.lower().endswith(".pdf"):
                content_type = "application/pdf"
            elif file.filename.lower().endswith(".doc"):
                content_type = "application/msword"
            elif file.filename.lower().endswith(".docx"):
                content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

            self.s3_client.put_object(
                Bucket=bucket_name,
                Key=key,
                Body=BytesIO(file_content),
                ContentType=content_type,
            )
        except Exception as e:
            import traceback

            traceback.print_exc()
            print(e)
            return {"message": "Error uploading file"}

        # response = self.generate_presigned_url(
        #     file_name=key, content_type="", bucket_name=bucket_name
        # )
        # response = self.get_presigned_url(bucket_name=bucket_name,object_key=key)
        # file_url = f"https://{get_settings().S3_BUCKET}.s3.{get_settings().S3_REGION}.amazonaws.com/{key}"
        print(key, "keyyyyyyyyyyyyyyyyyyy")

        return {"filename": key}
