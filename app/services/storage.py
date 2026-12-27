"""Persistent object storage adapter: Supabase S3 in production, local files in development."""
from pathlib import Path
import os
import shutil
import tempfile


def _client():
    import boto3
    from botocore.config import Config as BotoConfig
    endpoint = os.environ.get("SUPABASE_S3_ENDPOINT", "").strip()
    access = os.environ.get("SUPABASE_S3_ACCESS_KEY", "").strip()
    secret = os.environ.get("SUPABASE_S3_SECRET_KEY", "").strip()
    region = os.environ.get("SUPABASE_S3_REGION", "ap-southeast-1").strip()
    if not all([endpoint, access, secret]):
        raise RuntimeError("Supabase Storage belum dikonfigurasi. Lengkapi SUPABASE_S3_ENDPOINT, SUPABASE_S3_ACCESS_KEY, dan SUPABASE_S3_SECRET_KEY.")
    return boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=access,
                        aws_secret_access_key=secret, region_name=region,
                        config=BotoConfig(signature_version="s3v4", s3={"addressing_style": "path"}))


def put_file(key: str, local_path):
    bucket = os.environ.get("SUPABASE_S3_BUCKET", "dashboard-files")
    if os.environ.get("STORAGE_BACKEND", "local").lower() == "s3":
        _client().upload_file(str(local_path), bucket, key)
    else:
        root = Path(os.environ.get("UPLOAD_FOLDER", "private_storage")).resolve()
        target = (root / key).resolve()
        if root not in target.parents:
            raise ValueError("Invalid storage key")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local_path, target)


def get_file(key: str, local_path):
    bucket = os.environ.get("SUPABASE_S3_BUCKET", "dashboard-files")
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get("STORAGE_BACKEND", "local").lower() == "s3":
        _client().download_file(bucket, key, str(local_path))
    else:
        root = Path(os.environ.get("UPLOAD_FOLDER", "private_storage")).resolve()
        source = (root / key).resolve()
        if root not in source.parents or not source.is_file():
            raise FileNotFoundError(key)
        shutil.copyfile(source, local_path)
    return Path(local_path)


def delete_file(key: str):
    bucket = os.environ.get("SUPABASE_S3_BUCKET", "dashboard-files")
    if os.environ.get("STORAGE_BACKEND", "local").lower() == "s3":
        _client().delete_object(Bucket=bucket, Key=key)
    else:
        root = Path(os.environ.get("UPLOAD_FOLDER", "private_storage")).resolve()
        target = (root / key).resolve()
        if root in target.parents:
            target.unlink(missing_ok=True)


def delete_prefix(prefix: str):
    bucket = os.environ.get("SUPABASE_S3_BUCKET", "dashboard-files")
    if os.environ.get("STORAGE_BACKEND", "local").lower() == "s3":
        client = _client()
        token = None
        while True:
            args = {"Bucket": bucket, "Prefix": prefix}
            if token:
                args["ContinuationToken"] = token
            page = client.list_objects_v2(**args)
            objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
            if objects:
                client.delete_objects(Bucket=bucket, Delete={"Objects": objects})
            if not page.get("IsTruncated"):
                break
            token = page.get("NextContinuationToken")
    else:
        root = Path(os.environ.get("UPLOAD_FOLDER", "private_storage")).resolve()
        target = (root / prefix).resolve()
        if root in target.parents:
            shutil.rmtree(target, ignore_errors=True)
