from pydantic import BaseModel
from typing import List, Dict, Any


class CustomBaseModel(BaseModel):
    class Config:
        from_attributes = True
        use_enum_values = True


class InitiateBlobUploadModel(CustomBaseModel):
    file_name: str
    bucket_name: str


class CheckFileStatusModel(CustomBaseModel):
    file_name: str
    bucket_name: str


class GeneratePresignedURLModel(CustomBaseModel):
    file_name: str
    content_type: str
    bucket_name: str


class CompleteBlobUploadModel(CustomBaseModel):
    file_name: str
    upload_id: str
    parts: list
    bucket_name: str

class AbortBlobUploadModel(CustomBaseModel):
    file_name: str
    upload_id: str
    bucket_name: str


class DeleteFileStatusModel(CustomBaseModel):
    file_path: str
    # bucket_name: str

class MigrateCopyModel(CustomBaseModel):
    file_list: List[str]
    source_bucket_name: str
    target_bucket_name: str
    target_path: str
