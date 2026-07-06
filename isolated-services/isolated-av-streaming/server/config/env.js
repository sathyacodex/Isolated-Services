import "dotenv/config";

function required(name) {
  const v = process.env[name];
  if (!v) throw new Error(`Missing required env var: ${name}`);
  return v;
}

function bool(name, fallback = "false") {
  return String(process.env[name] ?? fallback).toLowerCase() === "true";
}

export const env = {
  NODE_ENV: process.env.NODE_ENV || "development",
  PORT: Number(process.env.PORT || 8000),

  // ✅ feature switch
  ENABLE_CHIME_SDK: process.env.ENABLE_CHIME_SDK ? bool("ENABLE_CHIME_SDK") : false,

  AWS_REGION: process.env.AWS_REGION || "eu-central-1",

  // ✅ only required if chime enabled
  AWS_ACCESS_KEY_ID: process.env.ENABLE_CHIME_SDK ? bool("ENABLE_CHIME_SDK") : false ? required("AWS_ACCESS_KEY_ID") : undefined,
  AWS_SECRET_ACCESS_KEY: process.env.ENABLE_CHIME_SDK ? bool("ENABLE_CHIME_SDK") : false ? required("AWS_SECRET_ACCESS_KEY") : undefined,

  CORS_ORIGINS: (process.env.CORS_ORIGINS || "http://localhost:5173,https://localhost:3001")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean),
};
