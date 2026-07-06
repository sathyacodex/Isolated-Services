export function createMultipartUploader({
  apiBase = "",
  uploadBaseUrl = "",
  endpoints,
  initialS3BucketName = "",
  fetchImpl,
} = {}) {
  const fetcher = fetchImpl || fetch;
  let resolvedS3BucketName = initialS3BucketName || "";

  function buildRecordingUploadUrl(endpointPath) {
    const base = uploadBaseUrl || "";
    const endpoint = String(endpointPath || "").trim();
    if (!endpoint) return base || "";
    if (/^https?:\/\//i.test(endpoint)) return endpoint;
    if (!base) return endpoint;
    return `${String(base).replace(/\/$/, "")}/${endpoint.replace(/^\//, "")}`;
  }

  async function recordingUploadPost(endpointPath, body) {
    const url = buildRecordingUploadUrl(endpointPath);
    const res = await fetcher(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || res.statusText || "Recording upload request failed");
    return data;
  }

  async function ensureS3BucketResolved() {
    if (resolvedS3BucketName) return resolvedS3BucketName;
    try {
      const res = await fetcher(`${apiBase}/api/config`);
      const data = await res.json().catch(() => ({}));
      resolvedS3BucketName = data?.S3Bucket || "";
    } catch {
      resolvedS3BucketName = resolvedS3BucketName || "";
    }
    return resolvedS3BucketName;
  }

  async function uploadRecordingMultipart(blob, filename, roomId) {
    if (!blob || !blob.size) throw new Error("Recording blob is empty");
    if (!endpoints?.initiate || !endpoints?.generate || !endpoints?.complete) {
      throw new Error("Recording upload endpoints are not configured");
    }

    await ensureS3BucketResolved();

    const initiated = await recordingUploadPost(endpoints.initiate, {
      filename,
      roomId,
      contentType: blob.type || "video/webm",
      bucket: resolvedS3BucketName || undefined,
    });

    const uploadId = initiated?.uploadId;
    const key = initiated?.key;
    if (!uploadId || !key) throw new Error("Invalid initiate multipart response");

    const MIN_PART_SIZE = 5 * 1024 * 1024;
    const TARGET_PART_SIZE = 8 * 1024 * 1024;
    const partSize = blob.size <= MIN_PART_SIZE ? blob.size : Math.max(MIN_PART_SIZE, TARGET_PART_SIZE);

    const parts = [];
    const totalParts = Math.ceil(blob.size / partSize);

    for (let partNumber = 1; partNumber <= totalParts; partNumber++) {
      const start = (partNumber - 1) * partSize;
      const end = Math.min(start + partSize, blob.size);
      const chunk = blob.slice(start, end);

      const { url } = await recordingUploadPost(endpoints.generate, {
        key,
        uploadId,
        partNumber,
        bucket: resolvedS3BucketName || undefined,
      });

      if (!url) throw new Error(`Missing presigned URL for part ${partNumber}`);

      const partUploadRes = await fetcher(url, {
        method: "PUT",
        body: chunk,
      });

      if (!partUploadRes.ok) {
        throw new Error(`Failed to upload part ${partNumber}/${totalParts}`);
      }

      const etag = partUploadRes.headers.get("etag");
      if (!etag) {
        throw new Error(`Missing ETag for uploaded part ${partNumber}`);
      }

      parts.push({ PartNumber: partNumber, ETag: etag });
    }

    return recordingUploadPost(endpoints.complete, {
      key,
      uploadId,
      parts,
      abortOnFailure: true,
      bucket: resolvedS3BucketName || undefined,
    });
  }

  return {
    uploadRecordingMultipart,
  };
}