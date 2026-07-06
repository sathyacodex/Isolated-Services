// server/server.js
import express from "express"
import https from "https"
import fs from "fs"
import path from "path"
import { fileURLToPath } from "url"
import { WebSocketServer } from "ws"
import mediasoup from "mediasoup"
import { config } from "./config.js"
import { env } from "./config/env.js"

import meetingrouter from "./routes/chime.routes.js"


const ENGINE = String(process.env.ENGINE || "mediasoup").toLowerCase(); // "mediasoup" | "chime"
const CHIME_ENABLED = !!env.ENABLE_CHIME_SDK;

// S3 client (optional)
let s3Client = null
if (config.s3?.enabled) {
  try {
    const {
      S3Client,
      PutObjectCommand,
      CreateMultipartUploadCommand,
      UploadPartCommand,
      CompleteMultipartUploadCommand,
      AbortMultipartUploadCommand,
      PutBucketCorsCommand,
      HeadObjectCommand,
    } = await import("@aws-sdk/client-s3")
    const { getSignedUrl } = await import("@aws-sdk/s3-request-presigner")
    s3Client = {
      S3Client,
      PutObjectCommand,
      CreateMultipartUploadCommand,
      UploadPartCommand,
      CompleteMultipartUploadCommand,
      AbortMultipartUploadCommand,
      PutBucketCorsCommand,
      HeadObjectCommand,
      getSignedUrl,
      instance: new S3Client({
        region: config.s3.region,
        requestChecksumCalculation: "WHEN_REQUIRED",
        ...(config.s3.accessKeyId && config.s3.secretAccessKey
          ? {
            credentials: {
              accessKeyId: config.s3.accessKeyId,
              secretAccessKey: config.s3.secretAccessKey,
            },
          }
          : {}),
      }),
    }
    console.log("S3 client initialized")

    if (config.s3.autoConfigureCors && config.s3.bucket) {
      await s3Client.instance.send(
        new s3Client.PutBucketCorsCommand({
          Bucket: config.s3.bucket,
          CORSConfiguration: {
            CORSRules: [
              {
                AllowedHeaders: ["*"],
                AllowedMethods: ["PUT", "POST", "GET", "HEAD"],
                AllowedOrigins: config.s3.corsAllowedOrigins,
                ExposeHeaders: ["ETag", "x-amz-request-id", "x-amz-id-2"],
                MaxAgeSeconds: 3000,
              },
            ],
          },
        })
      )

      console.log("S3 bucket CORS configured", {
        bucket: config.s3.bucket,
        allowedOrigins: config.s3.corsAllowedOrigins,
      })
    }
  } catch (e) {
    console.warn("S3 not available:", e?.message || e)
    config.s3.enabled = false
  }
}

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)

const app = express()

// parse JSON bodies for API
app.use(express.json())

// Allow CORS for API routes (useful when client is served from a different dev server)
app.use('/api', (req, res, next) => {
  const origin = req.headers.origin || '*'
  res.setHeader('Access-Control-Allow-Origin', origin)
  res.setHeader('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type')
  if (req.method === 'OPTIONS') return res.sendStatus(204)
  next()
})

// optional health endpoint
app.get("/health", (req, res) => res.send("OK"))

// Serve config to client
app.get('/api/config', (req, res) => {
  res.json({
    S3Bucket: config.s3?.bucket || null,
    S3Enabled: !!config.s3?.enabled,
  })
})


// Serve runtime config to client (so vanilla boot.js can decide engine)
app.get("/app-config.js", (req, res) => {
  res.type("application/javascript").send(`
    window.APP_CONFIG = {
      ENGINE: ${JSON.stringify(ENGINE)},
      API_BASE: ${JSON.stringify("")},        // keep empty when served same origin
      SIGNALING_URL: ${JSON.stringify("")},    // keep empty; mediasoup uses same host
      S3_BUCKET: ${JSON.stringify(config.s3?.bucket || "")},
      RECORDING_UPLOAD_BASE_URL: ${JSON.stringify("")},
      RECORDING_UPLOAD_INITIATE_URL: ${JSON.stringify("/api/recordings/initiate-multipart-upload")},
      RECORDING_UPLOAD_GENERATE_URL: ${JSON.stringify("/api/recordings/generate-presigned-url")},
      RECORDING_UPLOAD_COMPLETE_URL: ${JSON.stringify("/api/recordings/complete-multipart-upload")},
      RECORDING_UPLOAD_CHECK_URL: ${JSON.stringify("/api/recordings/check-file")},

    };
  `);
});

// Serve client folder always (same UI for both engines)
app.use(express.static(path.join(__dirname, "../client")));

// ✅ Mount Chime routes only when enabled
if (CHIME_ENABLED) {
  app.use("/api/meetings", meetingrouter);
  console.log("✅ Chime routes enabled at /api/meetings");
} else {
  console.log("🚫 Chime routes disabled");
}

// Always return index.html for deep links like /?room=ABC-123
app.get("*", (req, res) => {
  res.sendFile(path.join(__dirname, "../client/index.html"));
});

// Create room via API
app.post('/api/rooms', (req, res) => {
  try {
    const requested = (req.body && req.body.roomId) || null
    let roomId = null
    const ROOM_ID_REGEX = /^(?:[A-Z]{3}-\d{3}|[A-Z]{3}-\d{3}-[A-Z]{3})$/

    if (requested) {
      // normalize and validate enterprise format ABC-123 or ABC-123-XYZ
      const candidate = String(requested).trim().toUpperCase()
      if (!ROOM_ID_REGEX.test(candidate)) {
        return res.status(400).json({ error: 'invalid roomId format, expected ABC-123 or ABC-123-XYZ' })
      }
      roomId = candidate
    } else {
      // generate random id matching format
      const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
      const numbers = '0123456789'
      let part1 = ''
      let part2 = ''
      for (let i = 0; i < 3; i++) {
        part1 += letters[Math.floor(Math.random() * letters.length)]
        part2 += numbers[Math.floor(Math.random() * numbers.length)]
      }
      roomId = `${part1}-${part2}`
    }

    // ensure room exists (create router lazily)
    getOrCreateRoom(roomId).then(() => {
      const url = `${req.protocol}://${req.get('host')}${req.baseUrl || ''}/?room=${encodeURIComponent(roomId)}`
      return res.status(201).json({ roomId, url })
    }).catch((err) => {
      console.error('create room error', err)
      res.status(500).json({ error: 'could not create room' })
    })
  } catch (err) {
    console.error('api rooms error', err)
    res.status(500).json({ error: 'server error' })
  }
})

// Multipart upload endpoints for S3 recording uploads
app.post('/api/recordings/initiate-multipart-upload', async (req, res) => {
  if (!config.s3?.enabled || !s3Client) {
    return res.status(400).json({ error: 'S3 not enabled' })
  }

  try {
    const { filename, contentType, roomId } = req.body || {}
    if (!filename) return res.status(400).json({ error: 'filename required' })
    if (!roomId) return res.status(400).json({ error: 'roomId required' })

    const ROOM_ID_REGEX = /^(?:[A-Z]{3}-\d{3}|[A-Z]{3}-\d{3}-[A-Z]{3})$/i
    const normalizedRoomId = String(roomId).trim().toUpperCase()
    if (!ROOM_ID_REGEX.test(normalizedRoomId)) {
      return res.status(400).json({ error: 'invalid roomId format, expected ABC-123 or ABC-123-XYZ' })
    }

    const safeName = path.basename(String(filename)).replace(/[^a-zA-Z0-9._-]/g, '_')
    const key = `screen-recordings/${normalizedRoomId}/${safeName}`
    const command = new s3Client.CreateMultipartUploadCommand({
      Bucket: config.s3.bucket,
      Key: key,
      ContentType: contentType || 'video/webm',
    })

    const out = await s3Client.instance.send(command)
    if (!out?.UploadId) {
      return res.status(500).json({ error: 'Failed to initiate multipart upload' })
    }

    return res.json({
      uploadId: out.UploadId,
      key,
      bucket: config.s3.bucket,
      region: config.s3.region,
    })
  } catch (e) {
    console.error('initiate multipart upload error:', e)
    return res.status(500).json({ error: e?.message || 'server error' })
  }
})

app.post('/api/recordings/generate-presigned-url', async (req, res) => {
  if (!config.s3?.enabled || !s3Client) {
    return res.status(400).json({ error: 'S3 not enabled' })
  }

  try {
    const { key, uploadId, partNumber } = req.body || {}
    const parsedPartNumber = Number(partNumber)
    if (!key || !uploadId || !Number.isInteger(parsedPartNumber) || parsedPartNumber < 1) {
      return res.status(400).json({ error: 'key, uploadId and valid partNumber are required' })
    }

    const command = new s3Client.UploadPartCommand({
      Bucket: config.s3.bucket,
      Key: key,
      UploadId: uploadId,
      PartNumber: parsedPartNumber,
    })

    const url = await s3Client.getSignedUrl(s3Client.instance, command, {
      expiresIn: config.s3.presignExpiresIn,
    })

    return res.json({ url })
  } catch (e) {
    console.error('generate presigned part url error:', e)
    return res.status(500).json({ error: e?.message || 'server error' })
  }
})

app.post('/api/recordings/complete-multipart-upload', async (req, res) => {
  if (!config.s3?.enabled || !s3Client) {
    return res.status(400).json({ error: 'S3 not enabled' })
  }

  try {
    const { key, uploadId, parts, abortOnFailure } = req.body || {}
    if (!key || !uploadId || !Array.isArray(parts) || parts.length === 0) {
      return res.status(400).json({ error: 'key, uploadId and non-empty parts are required' })
    }

    const normalizedParts = parts
      .map((p) => ({
        PartNumber: Number(p?.PartNumber ?? p?.partNumber),
        ETag: String(p?.ETag ?? p?.etag ?? '').trim(),
      }))
      .filter((p) => Number.isInteger(p.PartNumber) && p.PartNumber > 0 && p.ETag)
      .sort((a, b) => a.PartNumber - b.PartNumber)

    if (normalizedParts.length !== parts.length) {
      return res.status(400).json({ error: 'invalid parts list' })
    }

    const command = new s3Client.CompleteMultipartUploadCommand({
      Bucket: config.s3.bucket,
      Key: key,
      UploadId: uploadId,
      MultipartUpload: {
        Parts: normalizedParts,
      },
    })

    const out = await s3Client.instance.send(command)
    return res.json({
      key,
      bucket: config.s3.bucket,
      location: out?.Location || null,
      etag: out?.ETag || null,
      versionId: out?.VersionId || null,
    })
  } catch (e) {
    console.error('complete multipart upload error:', e)

    const { key, uploadId, abortOnFailure } = req.body || {}
    if (abortOnFailure && key && uploadId) {
      try {
        await s3Client.instance.send(
          new s3Client.AbortMultipartUploadCommand({
            Bucket: config.s3.bucket,
            Key: key,
            UploadId: uploadId,
          })
        )
      } catch (abortErr) {
        console.error('abort multipart upload error:', abortErr)
      }
    }

    return res.status(500).json({ error: e?.message || 'server error' })
  }
})

app.post('/api/recordings/check-file', async (req, res) => {
  if (!config.s3?.enabled || !s3Client) {
    return res.status(400).json({ error: 'S3 not enabled' })
  }

  try {
    const { key } = req.body || {}
    const normalizedKey = String(key || '').trim()
    if (!normalizedKey) return res.status(400).json({ error: 'key is required' })

    if (!normalizedKey.includes('/') || normalizedKey.endsWith('/')) {
      return res.status(400).json({ error: 'invalid key path' })
    }

    const out = await s3Client.instance.send(
      new s3Client.HeadObjectCommand({
        Bucket: config.s3.bucket,
        Key: normalizedKey,
      })
    )

    return res.json({
      exists: true,
      key: normalizedKey,
      bucket: config.s3.bucket,
      size: out?.ContentLength ?? null,
      contentType: out?.ContentType ?? null,
      etag: out?.ETag ?? null,
      lastModified: out?.LastModified ?? null,
    })
  } catch (e) {
    const statusCode = e?.$metadata?.httpStatusCode
    const code = String(e?.name || e?.Code || '')
    const isNotFound = statusCode === 404 || code === 'NotFound' || code === 'NoSuchKey'
    if (isNotFound) {
      return res.json({ exists: false })
    }

    console.error('check file error:', e)
    return res.status(500).json({ error: e?.message || 'server error' })
  }
})

const httpsServer = https.createServer(
  {
    key: fs.readFileSync(path.join(__dirname, "certs", "key.pem")),
    cert: fs.readFileSync(path.join(__dirname, "certs", "cert.pem")),
  },
  app
)

httpsServer.listen(config.listenPort, config.listenIp, () => {
  console.log(`HTTPS server running: https://localhost:${config.listenPort}`)
})

const wss = new WebSocketServer({ server: httpsServer })

/**
 * ---------------- mediasoup core ----------------
 * Multi-room:
 * rooms: roomId -> { router, peers }
 */
let worker
const rooms = new Map() // roomId -> { router, peers: Map(peerId -> peerState) }
const hostConnections = new Map() // roomId -> WebSocket (for host to receive join requests)

// function cryptoRandomId() {
//   return Math.random().toString(6).slice(2) + Date.now().toString(6)
// }

function cryptoRandomId() {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
  const numbers = "0123456789"

  let part1 = ""
  let part2 = ""

  for (let i = 0; i < 3; i++) {
    part1 += letters[Math.floor(Math.random() * letters.length)]
    part2 += numbers[Math.floor(Math.random() * numbers.length)]
  }

  return `${part1}-${part2}`
}


function send(ws, msg) {
  if (ws.readyState === 1) ws.send(JSON.stringify(msg))
}

function broadcast(room, msg, exceptPeerId = null) {
  for (const [pid, p] of room.peers.entries()) {
    if (pid === exceptPeerId) continue
    send(p.ws, msg)
  }
}

// function getRoomIdFromReq(req) {
//   try {
//     const u = new URL(req.url, "https://dummy.local")
//     const rid = u.searchParams.get("room")
//     console.log("Extracted room id from query:", rid)
//     if (!rid || !rid.trim()) return null
//     return rid.trim()
//   } catch (err) {
//     console.error("Error extracting room id:", err)
//     return null
//   }
// }

function getRoomIdFromReq(req) {
  try {
    const u = new URL(req.url, "https://dummy.local")
    const rid = u.searchParams.get("room")
    const ROOM_ID_REGEX = /^(?:[A-Z]{3}-\d{3}|[A-Z]{3}-\d{3}-[A-Z]{3})$/i

    // console.log("Extracted room id from query:", rid)

    // ✅ Enterprise format: ABC-123 or ABC-123-XYZ
    if (!rid || !ROOM_ID_REGEX.test(rid)) {
      console.log("Invalid enterprise room id")
      return null
    }

    return rid.toUpperCase()
  } catch (err) {
    console.error("Error extracting room id:", err)
    return null
  }
}




async function initMediasoup() {
  worker = await mediasoup.createWorker({
    rtcMinPort: config.rtcMinPort,
    rtcMaxPort: config.rtcMaxPort,
  })

  worker.on("died", () => {
    console.error("mediasoup worker died. Exiting in 2s...")
    setTimeout(() => process.exit(1), 2000)
  })

  console.log("mediasoup worker created")
}

await initMediasoup()

async function getOrCreateRoom(roomId) {
  let room = rooms.get(roomId)
  if (room) return room

  const router = await worker.createRouter({ mediaCodecs: config.mediaCodecs })
  // room = { router, peers: new Map() }
  room = {
    router,
    peers: new Map(),
    e2ee: {
      keys: new Map(),   // peerId -> { pub, algo, ts }
      epoch: 1
    }
  };

  rooms.set(roomId, room)

  console.log("Created room:", roomId)
  return room
}

function cleanupPeerInRoom(room, roomId, peerId) {
  const peer = room?.peers?.get(peerId)
  if (!peer) return false

  for (const producerId of peer.producers.keys()) {
    broadcast(room, { action: "producerClosed", data: { producerId } }, peerId)
  }

  for (const c of peer.consumers.values()) {
    try { c.close() } catch { }
  }

  for (const p of peer.producers.values()) {
    try { p.close() } catch { }
  }

  for (const t of peer.transports.values()) {
    try { t.close() } catch { }
  }

  if (room.e2ee?.keys) {
    room.e2ee.keys.delete(peerId)
    broadcast(room, { action: "e2ee:peerKeyGone", data: { peerId } }, peerId)
  }

  room.peers.delete(peerId)
  console.log("peer disconnected:", peerId, "room:", roomId)

  broadcast(
    room,
    {
      action: "recordingStatus",
      data: {
        isRecording: false,
        byPeerId: peerId,
        byName: peer?.name || "Someone",
      },
    },
    peerId
  )

  if (room.peers.size === 0) {
    try { room.router.close() } catch { }
    rooms.delete(roomId)
    hostConnections.delete(roomId)
    console.log("Deleted empty room:", roomId)
  }

  return true
}

app.post('/api/rooms/:roomId/leave', (req, res) => {
  try {
    const roomId = String(req.params?.roomId || '').trim().toUpperCase()
    const peerId = String(req.body?.peerId || '').trim()

    if (!roomId || !peerId) {
      return res.status(400).json({ error: 'roomId and peerId are required' })
    }

    const room = rooms.get(roomId)
    if (!room) return res.json({ ok: true, removed: false, reason: 'room-not-found' })

    const removed = cleanupPeerInRoom(room, roomId, peerId)
    return res.json({ ok: true, removed })
  } catch (err) {
    console.error('leave room error', err)
    return res.status(500).json({ error: err?.message || 'server error' })
  }
})

// Create WebRTC transport helper (per-router)
async function createWebRtcTransport(router) {
  // NOTE: For real internet usage, listenIps[].ip should be a real interface IP,
  // and announcedIp should be set to a reachable public IP. For LAN/local it's fine.
  const transport = await router.createWebRtcTransport({
    listenIps: [
      {
        ip: config.webRtcListenIp,
        announcedIp: config.announcedIp,
      },
    ],
    enableUdp: true,
    enableTcp: true,
    preferUdp: true,
  })

  return transport
}

/**
 * ---------------- WebSocket signaling ----------------
 */
wss.on("connection", async (ws, req) => {
  // console.log("New WebSocket connection from", req.socket.remoteAddress)
  // console.log("Request URL:", req)

  const peerId = cryptoRandomId()

  const roomId = getRoomIdFromReq(req)

  // 🚫 Restrict if no room id
  if (!roomId) {
    send(ws, { action: "error", data: { message: "room id missing. use ?room=xxxx" } })
    try { ws.close(1008, "room id missing") } catch { }
    return
  }

  const room = await getOrCreateRoom(roomId)

  room.peers.set(peerId, {
    ws,
    roomId,
    name: null,
    transports: new Map(),
    producers: new Map(),
    consumers: new Map(),
    rtpCapabilities: null,
  })

  console.log("peer connected:", peerId, "room:", roomId)
  send(ws, { action: "welcome", peerId, roomId })

  ws.on("message", async (raw) => {
    let msg
    try {
      msg = JSON.parse(raw.toString())
    } catch {
      return
    }

    const peer = room.peers.get(peerId)
    if (!peer) return

    try {
      switch (msg.action) {
        case "getRouterRtpCapabilities": {
          send(ws, {
            action: "routerRtpCapabilities",
            data: room.router.rtpCapabilities,
          })
          break
        }

        case "e2ee:publishKey": {
          const { pub, algo } = msg.data || {};
          const cleanPub = typeof pub === "string" ? pub.trim() : null;
          const cleanAlgo = typeof algo === "string" ? algo.trim() : "unknown";

          if (!cleanPub || cleanPub.length > 5000) {
            send(ws, { action: "error", data: { message: "invalid e2ee pub key" } });
            break;
          }

          room.e2ee.keys.set(peerId, { pub: cleanPub, algo: cleanAlgo, ts: Date.now(), name: peer.name || null });

          // tell others a new key is available
          broadcast(
            room,
            {
              action: "e2ee:peerKey",
              data: { peerId, pub: cleanPub, algo: cleanAlgo, name: peer.name || null, epoch: room.e2ee.epoch },
            },
            peerId
          );

          // ack back (and include current epoch)
          send(ws, { action: "e2ee:publishKeyAck", data: { peerId, epoch: room.e2ee.epoch } });
          break;
        }

        case "e2ee:getKeys": {
          // return all current peers' public keys (excluding self by default)
          const list = [];
          for (const [pid, k] of room.e2ee.keys.entries()) {
            if (pid === peerId) continue;
            list.push({ peerId: pid, pub: k.pub, algo: k.algo, name: k.name || null, ts: k.ts });
          }
          send(ws, { action: "e2ee:keys", data: { epoch: room.e2ee.epoch, keys: list } });
          break;
        }

        /**
         * OPTIONAL: SenderKey distribution (recommended pattern)
         * Client generates a symmetric "senderKey" and encrypts it separately for each peer
         * and sends the wrapped blobs here. Server only forwards.
         *
         * data example:
         * {
         *   epoch: 2,
         *   fromPeerId: <auto>,
         *   wrapped: [{ toPeerId, blob }]
         * }
         */
        case "e2ee:senderKey": {
          const { epoch, wrapped } = msg.data || {};
          const e = Number(epoch || room.e2ee.epoch);

          if (!Array.isArray(wrapped) || wrapped.length > 200) {
            send(ws, { action: "error", data: { message: "invalid wrapped key payload" } });
            break;
          }

          // forward each wrapped key to its target peer
          for (const item of wrapped) {
            const toPeerId = item?.toPeerId;
            const blob = item?.blob;

            const target = room.peers.get(toPeerId);
            if (!target) continue;

            if (typeof blob !== "string" || blob.length > 20000) continue;

            send(target.ws, {
              action: "e2ee:senderKey",
              data: {
                epoch: e,
                fromPeerId: peerId,
                fromName: peer.name || null,
                blob, // opaque to server
              },
            });
          }

          send(ws, { action: "e2ee:senderKeyAck", data: { epoch: e } });
          break;
        }

        case "e2ee:rotate": {
          // epoch bump announcement (no secrets)
          room.e2ee.epoch = (room.e2ee.epoch || 1) + 1;
          broadcast(room, { action: "e2ee:epoch", data: { epoch: room.e2ee.epoch } }, null);
          send(ws, { action: "e2ee:rotateAck", data: { epoch: room.e2ee.epoch } });
          break;
        }


        case "createTransport": {
          const { direction } = msg.data // "send" | "recv"
          const transport = await createWebRtcTransport(room.router)
          peer.transports.set(transport.id, transport)

          transport.on("dtlsstatechange", (state) => {
            if (state === "closed") transport.close()
          })

          send(ws, {
            action: "transportCreated",
            data: {
              direction,
              id: transport.id,
              iceParameters: transport.iceParameters,
              iceCandidates: transport.iceCandidates,
              dtlsParameters: transport.dtlsParameters,
            },
          })
          break
        }

        case "connectTransport": {
          const { transportId, dtlsParameters } = msg.data
          const transport = peer.transports.get(transportId)
          if (!transport) throw new Error("transport not found")
          await transport.connect({ dtlsParameters })
          send(ws, { action: "transportConnected", data: { transportId } })
          break
        }

        case "produce": {
          const { transportId, kind, rtpParameters, requestId, appData = {} } = msg.data
          const transport = peer.transports.get(transportId)
          if (!transport) throw new Error("transport not found")

          const producer = await transport.produce({ kind, rtpParameters, appData })

          peer.producers.set(producer.id, producer)

          producer.on("transportclose", () => {
            peer.producers.delete(producer.id)
          })

          // notify everyone else in SAME room (include producer owner name when available)
          broadcast(
            room,
            {
              action: "newProducer",
              data: {
                producerId: producer.id,
                kind,
                mediaTag: producer.appData?.mediaTag || null,
                peerId,
                byName: peer.name || null,
              }
            },
            peerId
          )

          // reply to producer client (include requestId)
          send(ws, {
            action: "produced",
            data: { producerId: producer.id, requestId },
          })

          break
        }

        case "closeProducer": {
          const { producerId } = msg.data || {}
          const producer = peer.producers.get(producerId)
          if (!producer) break

          try { producer.close() } catch { }
          peer.producers.delete(producerId)

          // tell others in the same room to remove that tile
          broadcast(room, { action: "producerClosed", data: { producerId } }, peerId)

          // optional ack back to sender
          send(ws, { action: "producerClosedAck", data: { producerId } })
          break
        }

        case "consume": {
          const { transportId, producerId, rtpCapabilities } = msg.data

          peer.rtpCapabilities = rtpCapabilities

          if (!room.router.canConsume({ producerId, rtpCapabilities })) {
            send(ws, {
              action: "consumeError",
              data: { producerId, reason: "cannot consume" },
            })
            return
          }

          const transport = peer.transports.get(transportId)
          if (!transport) throw new Error("transport not found")

          const consumer = await transport.consume({
            producerId,
            rtpCapabilities,
            paused: true,
          })

          peer.consumers.set(consumer.id, consumer)

          consumer.on("transportclose", () => {
            peer.consumers.delete(consumer.id)
          })

          consumer.on("producerclose", () => {
            peer.consumers.delete(consumer.id)
            send(ws, { action: "producerClosed", data: { producerId } })
            try {
              consumer.close()
            } catch { }
          })

          send(ws, {
            action: "consumed",
            data: {
              producerId,
              id: consumer.id,
              kind: consumer.kind,
              rtpParameters: consumer.rtpParameters,
            },
          })

          break
        }

        case "resume": {
          const { consumerId } = msg.data
          const consumer = peer.consumers.get(consumerId)
          if (!consumer) return
          await consumer.resume()
          if (consumer.kind === "video" && typeof consumer.requestKeyFrame === "function") {
            try {
              await consumer.requestKeyFrame()
            } catch (e) {
              console.warn("requestKeyFrame failed:", e?.message || e)
            }
          }
          send(ws, { action: "resumed", data: { consumerId } })
          break
        }

        // case "getProducers": {
        //   // only producers in SAME room (excluding self)
        //   const list = []
        //   for (const [pid, p] of room.peers.entries()) {
        //     if (pid === peerId) continue
        //     for (const producerId of p.producers.keys()) list.push(producerId)
        //   }

        //   send(ws, { action: "producersList", data: { producerIds: list } })
        //   break
        // }

        case "getProducers": {
          const list = []
          for (const [pid, p] of room.peers.entries()) {
            if (pid === peerId) continue
            for (const producer of p.producers.values()) {
              list.push({
                producerId: producer.id,
                kind: producer.kind,
                mediaTag: producer.appData?.mediaTag || null,
                peerId: pid,
                byName: p.name || null,
              })
            }
          }
          send(ws, { action: "producersList", data: { producers: list } })
          break
        }


        case "setName": {
          const { name } = msg.data || {}
          peer.name = (name || "").trim().slice(0, 40) || null
          send(ws, { action: "nameSet", data: { name: peer.name } })
          break
        }

        case "registerHost": {
          // Store this WebSocket as the host connection for this room
          const { hostKey } = msg.data || {}
          if (hostKey) {
            hostConnections.set(roomId, { ws, hostKey })
            send(ws, { action: "hostRegistered", data: { roomId } })
            console.log(`Host registered for room: ${roomId}`)
          } else {
            send(ws, { action: "error", data: { message: "hostKey required for registerHost" } })
          }
          break
        }

        case "chat": {
          const { text } = msg.data || {}
          const clean = String(text || "").slice(0, 1000)
          const ts = Date.now()

          // broadcast chat to everyone in the room (include sender)
          broadcast(room, {
            action: "chat",
            data: {
              text: clean,
              from: peer.name || "Peer",
              fromPeerId: peerId,
              ts,
            },
          }, null)

          // optional ack to sender
          send(ws, { action: "chatAck", data: { ts } })
          break
        }

        case "recordingStatus": {
          const { isRecording } = msg.data || {}

          // broadcast to everyone else in SAME room
          broadcast(
            room,
            {
              action: "recordingStatus",
              data: {
                isRecording: !!isRecording,
                byPeerId: peerId,
                byName: peer.name || msg.data?.byName || "Someone",
              },
            },
            peerId
          )

          // optional ack back to sender
          send(ws, { action: "recordingAck", data: { isRecording: !!isRecording } })

          break
        }

        default:
          break
      }
    } catch (e) {
      console.error("WS handler error:", e)
      send(ws, { action: "error", data: { message: e?.message || "unknown" } })
    }
  })

  ws.on("close", () => {
    cleanupPeerInRoom(room, roomId, peerId)


  })
})

// Export for use in routes (e.g., notify host of join requests)
export function notifyHost(roomId, message) {
  const hostConn = hostConnections.get(roomId)
  if (hostConn && hostConn.ws && hostConn.ws.readyState === 1) {
    hostConn.ws.send(JSON.stringify(message))
    return true
  }
  return false
}

export function notifyRoom(roomId, message, exceptPeerId = null) {
  const room = rooms.get(String(roomId || "").toUpperCase())
  if (!room) return false
  broadcast(room, message, exceptPeerId)
  return true
}
