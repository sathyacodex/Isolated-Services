import 'dotenv/config';

export const config = {
  listenIp: "0.0.0.0",
  listenPort: 3004,

  webRtcListenIp: "0.0.0.0",


  rtcMinPort: 40000,
  rtcMaxPort: 40100,

  // announcedIp: undefined,
  announcedIp: "192.168.1.30",

  s3: {
    enabled: String(process.env.S3_ENABLED ?? "true").toLowerCase() === "true" && !!process.env.S3_BUCKET,
    bucket: process.env.S3_BUCKET,
    region: process.env.AWS_REGION || "eu-central-1",
    accessKeyId: process.env.AWS_ACCESS_KEY_ID,
    secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
    presignExpiresIn: Number(process.env.S3_PRESIGN_EXPIRES_IN || 3600),
    autoConfigureCors: String(process.env.S3_AUTO_CONFIGURE_CORS ?? "true").toLowerCase() === "true",
    corsAllowedOrigins: (process.env.S3_CORS_ALLOWED_ORIGINS || "https://localhost:3004,http://localhost:3004")
      .split(",")
      .map((v) => v.trim())
      .filter(Boolean),
  },

  mediaCodecs: [
    {
      kind: "audio",
      mimeType: "audio/opus",
      clockRate: 48000,
      channels: 2,
    },
    {
      kind: "video",
      mimeType: "video/VP8",
      clockRate: 90000,
      parameters: {},
    },
  ],
};
