// with e2ee

// client/client.js
import mediasoupClient from "https://esm.sh/mediasoup-client@3"
export function startMediasoupClient() {
  /* ---------------- core state ---------------- */
  let ws
  let device
  let peerId
  let mySenderKey = null

  let sendTransport
  let recvTransport

  let localStream

  // UI states
  let isMuted = false
  let isCamOff = false
  let isScreenShared = false
  let isRecording = false

  let facingMode = "user" // "user" (front) | "environment" (back)
  let currentVideoDeviceId = null
  let preferredCameraDeviceId = null
  let pendingInitialCameraRecovery = false
  let cameraRecoveryInProgress = false

  // Producers
  let micProducer = null
  let camProducer = null

  let screenStream = null
  let screenProducer = null

  const producerMeta = new Map() // producerId -> { mediaTag }


  /* ---------------- screen recording ---------------- */
  let recRecorder = null
  let recChunks = []
  let recStream = null
  let recStartTs = null

  /* ---------------- UI refs (new VC UI) ---------------- */
  const logEl = document.getElementById("log")

  const stageVideo = document.getElementById("stageVideo")
  const stageNameEl = document.getElementById("stageName")
  const stageTagEl = document.getElementById("stageTag")

  const tilesEl = document.getElementById("tiles")
  const countPill = document.getElementById("countPill")
  const roomPill = document.getElementById("roomPill")

  // Lobby elements
  const lobbyEl = document.getElementById("lobby")
  const lobbyCreateBtn = document.getElementById("lobbyCreate")
  const lobbyJoinBtn = document.getElementById("lobbyJoin")
  const lobbyInput = document.getElementById("lobbyInput")
  const lobbyNameInput = document.getElementById("lobbyName")
  const lobbyErrorEl = document.getElementById("lobbyError")


  // Display name (required)
  function getDisplayName() {
    const fromInput = (lobbyNameInput?.value || "").trim()
    const fromStore = (sessionStorage.getItem("displayName") || "").trim()
    return fromInput || fromStore
  }

  function persistDisplayName(name) {
    try { sessionStorage.setItem("displayName", (name || "").trim()) } catch { }
  }

  function showLobbyError(msg) {
    if (lobbyErrorEl) {
      lobbyErrorEl.textContent = msg
      lobbyErrorEl.style.display = "block"
    }
  }

  function requireDisplayName() {
    const name = getDisplayName()
    if (name) {
      persistDisplayName(name)
      return name
    }
    if (lobbyEl) lobbyEl.style.display = "flex"
    showLobbyError("Enter your name to join")
    try { lobbyNameInput?.focus() } catch { }
    return null
  }



  // Chat elements
  const chatPanel = document.getElementById("chatPanel")
  const chatList = document.getElementById("chatList")
  const chatInput = document.getElementById("chatInput")
  const chatSend = document.getElementById("chatSend")
  const btnToggleChat = document.getElementById("btnToggleChat")


  const peerAudioLevels = new Map()   // peerId -> level 0..1
  const peerMeters = new Map()        // peerId -> stopFn
  let activeSpeakerPeerId = null

  const SPEAK_THRESHOLD = 0.045        // tweak if needed (0.02-0.06 typical)



  // ---- recording notify UI ----

  const remoteRecordingPeers = new Map() // peerId -> byName
  let recBannerEl = document.getElementById("recBanner")

  function ensureRecBanner() {
    if (recBannerEl) return recBannerEl

    recBannerEl = document.createElement("div")
    recBannerEl.id = "recBanner"
    recBannerEl.className = "rec-banner"
    recBannerEl.style.display = "none"
    document.body.appendChild(recBannerEl)
    return recBannerEl
  }

  function updateRecBanner() {
    const el = ensureRecBanner()
    if (remoteRecordingPeers.size === 0) {
      el.style.display = "none"
      el.textContent = ""
      return
    }

    const names = [...remoteRecordingPeers.values()].filter(Boolean)
    const who = names.length ? names.join(", ") : "Someone"
    el.textContent = `⛔ Recording in progress • ${who}`
    el.style.display = "block"
  }

  function setTileRecordingDot(tileId, isOn) {
    const t = tiles.get(tileId)
    if (!t || !t.el) return

    let badge = t.el.querySelector(".rec-dot")
    if (!badge) {
      badge = document.createElement("div")
      badge.className = "rec-dot"
      badge.title = "Recording"
      t.el.appendChild(badge)
    }

    badge.style.display = isOn ? "block" : "none"
  }



  const audioEls = new Map()

  // ✅ Keep Consumers alive (avoid GC black video)
  const consumers = new Map() // consumerId -> consumer

  // ✅ Consume queue (handle producers arriving before recvTransport)
  const pendingProducers = new Set()
  const consumedProducerIds = new Set()
  const consumeRetryCount = new Map() // producerId -> retry attempts

  /* ---------------- helpers ---------------- */

  function log(...args) {
    const s = args
      .map((a) => (typeof a === "string" ? a : JSON.stringify(a, null, 2)))
      .join(" ")
    if (logEl) {
      logEl.textContent += s + "\n"
      logEl.scrollTop = logEl.scrollHeight
    }
    console.log(...args)
  }

  function wsSend(action, data = {}) {
    if (!ws || ws.readyState !== 1) return
    ws.send(JSON.stringify({ action, data }))
  }

  function onceWsReady(socket) {
    return new Promise((resolve, reject) => {
      if (socket.readyState === 1) return resolve()
      socket.addEventListener("open", resolve, { once: true })
      socket.addEventListener("error", reject, { once: true })
    })
  }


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


  /* ---------------- E2EE (Insertable Streams) ----------------
     Works in Chromium-based browsers (Chrome/Edge). Safari/Firefox may not support yet.
     - SFU (mediasoup) still routes media, but cannot decrypt payload.
     - We use a per-sender symmetric "senderKey" (AES-GCM) to encrypt encoded frames.
     - SenderKey is wrapped separately for each peer using ECDH (P-256) + AES-GCM.
  -------------------------------------------------------------- */

  const E2EE = {
    enabled: (sessionStorage.getItem("mediasoupE2EE") || "false").trim().toLowerCase() === "true", // opt-in: set sessionStorage.mediasoupE2EE=true
    algo: "ECDH-P256/AES-GCM",
    epoch: 1,

    // Identity keypair (ECDH)
    idKeyPair: null,          // CryptoKeyPair
    pubJwkB64: null,          // base64(JSON(JWK))

    // Remote identity public keys: peerId -> CryptoKey
    remoteIdKeys: new Map(),

    // Our current sender key (used to encrypt our outgoing frames)
    mySenderKey: null,        // CryptoKey (AES-GCM)
    mySenderKeyRaw: null,     // ArrayBuffer (32 bytes)

    // Remote sender keys: fromPeerId -> CryptoKey (AES-GCM)
    remoteSenderKeys: new Map(),

    // Track transforms references so we can stop/replace later if needed
    senderTransforms: new Map(),   // producerId -> { sender, stop }
    receiverTransforms: new Map(), // consumerId -> { receiver, stop }

    // simple key-request debounce
    _askedKeys: false,
  }

  function b64encodeBytes(u8) {
    let s = ""
    for (let i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i])
    return btoa(s)
  }
  function b64decodeToBytes(b64) {
    const bin = atob(b64)
    const u8 = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i)
    return u8
  }
  function jsonToB64(obj) {
    return b64encodeBytes(new TextEncoder().encode(JSON.stringify(obj)))
  }
  function b64ToJson(b64) {
    return JSON.parse(new TextDecoder().decode(b64decodeToBytes(b64)))
  }

  function supportsInsertableStreams() {
    // Chrome/Edge: sender.createEncodedStreams
    return !!(window.RTCRtpSender && RTCRtpSender.prototype && RTCRtpSender.prototype.createEncodedStreams)
  }

  async function e2eeInit() {
    if (!E2EE.enabled) return
    if (!supportsInsertableStreams()) {
      log("E2EE: Insertable Streams not supported in this browser (E2EE disabled).")
      E2EE.enabled = false
      return
    }
    if (E2EE.idKeyPair) return

    E2EE.idKeyPair = await crypto.subtle.generateKey(
      { name: "ECDH", namedCurve: "P-256" },
      true,
      ["deriveKey", "deriveBits"]
    )

    const jwk = await crypto.subtle.exportKey("jwk", E2EE.idKeyPair.publicKey)
    E2EE.pubJwkB64 = jsonToB64(jwk)

    // Create our sender key right away (so we can wrap for any peer that joins later)
    await e2eeEnsureMySenderKey()

    log("E2EE: ready", { algo: E2EE.algo })
  }

  async function e2eeEnsureMySenderKey() {
    if (E2EE.mySenderKey && E2EE.mySenderKeyRaw) return
    const raw = crypto.getRandomValues(new Uint8Array(32)).buffer
    const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"])
    E2EE.mySenderKey = key
    E2EE.mySenderKeyRaw = raw
  }

  // Derive a wrapping key from our private + their public (ECDH -> AES-GCM)
  async function e2eeDeriveWrapKey(theirPubKey) {
    return crypto.subtle.deriveKey(
      { name: "ECDH", public: theirPubKey },
      E2EE.idKeyPair.privateKey,
      { name: "AES-GCM", length: 256 },
      false,
      ["encrypt", "decrypt"]
    )
  }

  async function e2eeImportRemotePubKey(pubJwkB64) {
    const jwk = b64ToJson(pubJwkB64)
    return crypto.subtle.importKey("jwk", jwk, { name: "ECDH", namedCurve: "P-256" }, true, [])
  }

  // Wrap our sender key for a specific peer and send via signaling
  async function e2eeSendMySenderKeyToPeer(toPeerId) {
    if (!E2EE.enabled) return
    const theirPub = E2EE.remoteIdKeys.get(toPeerId)
    if (!theirPub) return

    await e2eeEnsureMySenderKey()
    const wrapKey = await e2eeDeriveWrapKey(theirPub)

    const iv = crypto.getRandomValues(new Uint8Array(12))
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, wrapKey, E2EE.mySenderKeyRaw)

    const blob = b64encodeBytes(new Uint8Array([...iv, ...new Uint8Array(ct)]))
    wsSend("e2ee:senderKey", { epoch: E2EE.epoch, wrapped: [{ toPeerId, blob }] })
  }

  // Unwrap a remote sender key sent to us
  async function e2eeReceiveSenderKey(fromPeerId, blobB64) {
    if (!E2EE.enabled) return
    const theirPub = E2EE.remoteIdKeys.get(fromPeerId)
    if (!theirPub) {
      // we don't know their identity key yet; ask for keys
      if (!E2EE._askedKeys) {
        E2EE._askedKeys = true
        wsSend("e2ee:getKeys", {})
        setTimeout(() => (E2EE._askedKeys = false), 1000)
      }
      return
    }

    const wrapKey = await e2eeDeriveWrapKey(theirPub)

    const bytes = b64decodeToBytes(blobB64)
    if (bytes.length < 13) return
    const iv = bytes.slice(0, 12)
    const ct = bytes.slice(12)

    const raw = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, wrapKey, ct)
    const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"])
    E2EE.remoteSenderKeys.set(fromPeerId, key)
    log("E2EE: received senderKey from", fromPeerId)
  }

  /* ---- Frame encryption/decryption transforms ---- */

  function makeEncryptTransform(getKeyFn) {
    return new TransformStream({
      async transform(encodedFrame, controller) {
        try {
          const key = await getKeyFn()
          if (!key) return controller.enqueue(encodedFrame)

          const iv = crypto.getRandomValues(new Uint8Array(12))
          const data = new Uint8Array(encodedFrame.data)
          const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, data)

          // prepend iv so receiver can decrypt
          const out = new Uint8Array(12 + ct.byteLength)
          out.set(iv, 0)
          out.set(new Uint8Array(ct), 12)
          encodedFrame.data = out.buffer
          controller.enqueue(encodedFrame)
        } catch (e) {
          // fail open to avoid breaking the call completely
          controller.enqueue(encodedFrame)
        }
      },
    })
  }

  function makeDecryptTransform(getKeyFn) {
    return new TransformStream({
      async transform(encodedFrame, controller) {
        try {
          const key = await getKeyFn()
          if (!key) return controller.enqueue(encodedFrame)

          const data = new Uint8Array(encodedFrame.data)
          if (data.length < 13) return controller.enqueue(encodedFrame)

          const iv = data.slice(0, 12)
          const ct = data.slice(12)

          const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ct)
          encodedFrame.data = pt
          controller.enqueue(encodedFrame)
        } catch (e) {
          // if decrypt fails (wrong key), drop the frame (prevents glitchy decode)
          // video may freeze briefly until keys are correct
        }
      },
    })
  }

  // Attach encryption to a mediasoup Producer (outgoing)
  function e2eeAttachToProducer(producer) {
    if (!E2EE.enabled || !producer?.rtpSender) return
    if (E2EE.senderTransforms.has(producer.id)) return

    try {
      const sender = producer.rtpSender
      const { readable, writable } = sender.createEncodedStreams()
      const enc = makeEncryptTransform(async () => E2EE.mySenderKey)
      readable.pipeThrough(enc).pipeTo(writable)

      E2EE.senderTransforms.set(producer.id, { sender })
      log("E2EE: encrypt attached to producer", producer.id)
    } catch (e) {
      log("E2EE: attach producer failed:", e?.message || e)
    }
  }

  // Attach decryption to a mediasoup Consumer (incoming)
  function e2eeAttachToConsumer(consumer, fromPeerId) {
    if (!E2EE.enabled || !consumer?.rtpReceiver) return
    if (E2EE.receiverTransforms.has(consumer.id)) return

    try {
      const receiver = consumer.rtpReceiver
      const { readable, writable } = receiver.createEncodedStreams()
      const dec = makeDecryptTransform(async () => E2EE.remoteSenderKeys.get(fromPeerId))
      readable.pipeThrough(dec).pipeTo(writable)

      E2EE.receiverTransforms.set(consumer.id, { receiver })
      log("E2EE: decrypt attached to consumer", consumer.id, "from", fromPeerId)
    } catch (e) {
      log("E2EE: attach consumer failed:", e?.message || e)
    }
  }

  function getAudioTrack() {
    return localStream?.getAudioTracks?.()[0] || null
  }

  function getVideoTrack() {
    return localStream?.getVideoTracks?.()[0] || null
  }

  function iconMarkup(token) {
    const map = {
      "🎤": "fa-solid fa-microphone",
      "🔇": "fa-solid fa-microphone-slash",
      "🎥": "fa-solid fa-video",
      "📹": "fa-solid fa-video-slash",
      "🚫": "fa-solid fa-video-slash",
      "🖥️": "fa-solid fa-display",
      "⛔": "fa-solid fa-ban",
      "⏺️": "fa-solid fa-circle-dot",
      "⏹️": "fa-solid fa-stop",
      "🔄": "fa-solid fa-rotate-right",
    }

    const cls = map[token]
    if (cls) return `<i class="${cls}"></i>`
    return token
  }

  function setButton(id, text, disabled = false) {
    const el = document.getElementById(id)
    if (!el) return
    el.innerHTML = iconMarkup(text)
    el.disabled = disabled
  }

  function setStageMeta(name, tag) {
    if (stageNameEl) stageNameEl.textContent = name
    if (stageTagEl) stageTagEl.textContent = tag
  }

  function getRoomId() {
    const url = new URL(location.href)
    const rid = (url.searchParams.get("room") || "").trim().toUpperCase()
    return rid || null
  }

  /* ---------------- Lobby UI (create/join room) ---------------- */
  // function showLobbyIfNeeded() {
  //   // const url = new URL(location.href)
  //   // const rid = url.searchParams.get("room")
  //   // if (!rid && lobbyEl) {
  //   //   lobbyEl.style.display = "flex"
  //   // } else if (lobbyEl) {
  //   //   lobbyEl.style.display = "none"
  //   // }

  // }


  function showLobbyIfNeeded() {
    const rid = getRoomId()

    if (!rid) {
      location.href = "/lobby.html"
      return
    }

    const hasName = !!getDisplayName()
    if (!hasName) {
      const suffix = Math.random().toString(36).slice(2, 6).toUpperCase()
      persistDisplayName(`Guest-${suffix}`)
    }
  }

  function hideLobby() {
    if (lobbyEl) lobbyEl.style.display = "none"
  }

  async function createRoomViaApi() {
    if (!requireDisplayName()) return

    if (!lobbyErrorEl) return
    lobbyErrorEl.textContent = ""
    lobbyErrorEl.style.display = "none"
    try {
      const res = await fetch('/api/rooms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) })
      if (!res.ok) {
        const txt = await res.text()
        throw new Error(txt || res.statusText)
      }
      const data = await res.json()
      const url = new URL(location.href)
      url.searchParams.set('room', data.roomId)
      history.replaceState({}, '', url.toString())
      hideLobby()
      join().catch((e) => log('join failed:', e?.message || e))
    } catch (e) {
      lobbyErrorEl.textContent = e?.message || String(e)
      lobbyErrorEl.style.display = 'block'
    }
  }

  function joinRoomFromInput() {

    const name = requireDisplayName()
    if (!name) return


    if (!lobbyInput) return
    const val = (lobbyInput.value || '').trim()
    if (!val) {
      if (lobbyErrorEl) {
        lobbyErrorEl.textContent = 'Enter a room id'
        lobbyErrorEl.style.display = 'block'
      }
      return
    }
    const url = new URL(location.href)
    url.searchParams.set('room', val)
    history.replaceState({}, '', url.toString())
    hideLobby()
    join().catch((e) => log('join failed:', e?.message || e))
  }

  // attach listeners if elements present
  if (lobbyCreateBtn) lobbyCreateBtn.onclick = createRoomViaApi
  if (lobbyJoinBtn) lobbyJoinBtn.onclick = joinRoomFromInput

  // chat send handlers
  if (chatSend && chatInput) chatSend.onclick = () => {
    const txt = (chatInput.value || '').trim()
    if (!txt) return
    wsSend('chat', { text: txt })
    chatInput.value = ''
  }

  if (chatInput) chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      chatSend?.click()
    }
  })

  // toggle chat visibility
  function setChatVisible(on) {
    if (!chatPanel) return
    chatPanel.style.display = on ? 'flex' : 'none'
    if (btnToggleChat) btnToggleChat.textContent = on ? 'Hide Chat' : 'Chat'
  }

  function toggleChat() {
    if (!chatPanel) return setChatVisible(true)
    const cur = getComputedStyle(chatPanel).display
    setChatVisible(cur === 'none')
  }

  if (btnToggleChat) btnToggleChat.addEventListener('click', () => toggleChat())

  // initialize chat visibility to visible
  setChatVisible(true)

  // separate lobby page handles room/name collection
  showLobbyIfNeeded()

  if (getRoomId() && getDisplayName()) {
    join().catch((e) => log("join failed:", e?.message || e))
  }


  function setRecordingDotsForPeer(peerId, isOn) {
    for (const [producerId, meta] of producerMeta.entries()) {
      if (meta?.ownerPeerId === peerId) setTileRecordingDot(producerId, isOn)
    }
  }

  function updateActiveSpeaker() {
    // pick highest level above threshold (excluding self)
    let bestPeer = null
    let best = SPEAK_THRESHOLD

    for (const [pid, lvl] of peerAudioLevels.entries()) {
      if (pid === "local") continue // exclude self from active speaker
      if (lvl > best) {
        best = lvl
        bestPeer = pid
      }
    }

    setActiveSpeaker(bestPeer) // null means none highlighted
  }


  async function getCameraStream({ facingMode, deviceId } = {}) {
    const video = deviceId
      ? { deviceId: { exact: deviceId } }
      : { facingMode: { ideal: facingMode || "user" } }

    return navigator.mediaDevices.getUserMedia({ video, audio: false })
  }

  function startAudioMeterForPeer(peerId, stream) {
    if (!peerId || !stream) return

    // stop existing meter for this peer
    const prev = peerMeters.get(peerId)
    if (prev) prev()

    // AudioContext must be created after user gesture (your Join click is a gesture)
    const AudioCtx = window.AudioContext || window.webkitAudioContext
    if (!AudioCtx) return

    const ctx = new AudioCtx()
    const src = ctx.createMediaStreamSource(stream)
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 512

    src.connect(analyser)

    const data = new Uint8Array(analyser.fftSize)
    let running = true

    const tick = () => {
      if (!running) return

      analyser.getByteTimeDomainData(data)

      // RMS loudness
      let sum = 0
      for (let i = 0; i < data.length; i++) {
        const v = (data[i] - 128) / 128
        sum += v * v
      }
      const rms = Math.sqrt(sum / data.length) // 0..~1

      peerAudioLevels.set(peerId, rms)
      updateActiveSpeaker()

      setTimeout(tick, 160)
    }

    tick()

    const stop = () => {
      running = false
      try { src.disconnect() } catch { }
      try { analyser.disconnect() } catch { }
      try { ctx.close() } catch { }
      peerAudioLevels.delete(peerId)
    }

    peerMeters.set(peerId, stop)
  }

  function setActiveSpeaker(peerId) {
    if (activeSpeakerPeerId === peerId) return
    activeSpeakerPeerId = peerId

    for (const [tileId, t] of tiles.entries()) {
      if (!t?.el) continue

      if (tileId === "local") {
        t.el.classList.toggle("active-speaker", peerId === "local")
        continue
      }

      const meta = producerMeta.get(tileId)
      const owner = meta?.ownerPeerId

      t.el.classList.toggle("active-speaker", owner && owner === peerId)
    }
  }







  /* ---------------- producer consume queue ---------------- */
  function enqueueConsume(producerId, mediaTag = null, ownerPeerId = null, ownerName = null) {
    if (!producerId) return
    if (consumedProducerIds.has(producerId)) return

    producerMeta.set(producerId, { mediaTag, ownerPeerId, ownerName }) // store mediaTag, ownerPeerId and ownerName for UI
    pendingProducers.add(producerId)

    flushConsumeQueue()
  }

  async function flushConsumeQueue() {
    if (!recvTransport || !device) return

    const list = [...pendingProducers]
    pendingProducers.clear()

    for (const pid of list) {
      try {
        await consumeProducer(pid)
      } catch (e) {
        pendingProducers.add(pid)
        log("consume queued retry:", pid, e?.message || e)
      }
    }
  }

  /* ---------------- tiles (participants grid) ---------------- */
  let pinnedTileId = "local" // "local" or producerId
  const tiles = new Map() // tileId -> { el, videoEl, stream, name, tag }

  function updateCount() {
    if (countPill) countPill.textContent = String(tiles.size)
  }

  function addChatMessage({ from = 'Peer', text = '', ts = Date.now(), fromPeerId = null } = {}) {
    if (!chatList) return
    const item = document.createElement('div')
    item.className = 'chat-item'

    const who = document.createElement('span')
    who.className = 'who'
    who.textContent = from

    const txt = document.createElement('span')
    txt.className = 'txt'
    txt.textContent = ` ${text}`

    item.appendChild(who)
    item.appendChild(txt)

    // simple highlight for own messages
    if (fromPeerId && fromPeerId === peerId) item.style.opacity = '0.8'

    chatList.appendChild(item)
    chatList.scrollTop = chatList.scrollHeight
  }

  function createTile({ tileId, name, tag, stream, mutedDot = false }) {
    if (!tilesEl) return

    const tile = document.createElement("div")
    tile.className = "tile"
    tile.dataset.id = tileId

    const v = document.createElement("video")
    v.autoplay = true
    v.playsInline = true

    // ✅ allow autoplay
    v.muted = true

    v.srcObject = stream

    // ✅ ensure playback starts
    v.addEventListener("loadedmetadata", () => {
      v.play().catch((e) => log("tile play blocked:", e?.message || e))
    })

    const nameEl = document.createElement("div")
    nameEl.className = "name"
    nameEl.textContent = name

    const status = document.createElement("div")
    status.className = "status"

    const dot = document.createElement("div")
    dot.className = `dot ${mutedDot ? "muted" : "ok"}`
    status.appendChild(dot)

    tile.appendChild(v)
    tile.appendChild(nameEl)
    tile.appendChild(status)

    tile.onclick = () => {
      pinnedTileId = tileId
      stageVideo.srcObject = stream
      setStageMeta(name, tag)
      stageVideo.play?.().catch(() => { })
    }

    tilesEl.appendChild(tile)

    tiles.set(tileId, { el: tile, videoEl: v, stream, name, tag })
    updateCount()
  }

  function removeTile(tileId) {
    const t = tiles.get(tileId)
    if (!t) return
    t.el.remove()
    tiles.delete(tileId)
    updateCount()

    if (pinnedTileId === tileId) {
      pinnedTileId = "local"
      const local = tiles.get("local")
      if (local) {
        stageVideo.srcObject = local.stream
        setStageMeta(local.name, local.tag)
        stageVideo.play?.().catch(() => { })
      }
    }
  }

  function renderLocalTile(stream) {
    if (tiles.has("local")) return
    createTile({ tileId: "local", name: "You", tag: "camera", stream })
  }

  /* ---------------- mediasoup flow ---------------- */
  async function loadDevice(routerRtpCapabilities) {
    device = new mediasoupClient.Device()
    await device.load({ routerRtpCapabilities })
    log("Device loaded")
  }

  async function startMediaAndTransports() {
    const preJoinCameraOn = (sessionStorage.getItem("preJoinCameraOn") || "true").trim().toLowerCase() !== "false"
    const preJoinCameraDeviceId = (sessionStorage.getItem("preJoinCameraDeviceId") || "").trim()

    const audioConstraints = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    }

    async function getLocalStreamWithFallback() {
      if (!preJoinCameraOn) {
        return navigator.mediaDevices.getUserMedia({ video: false, audio: audioConstraints })
      }

      if (preJoinCameraDeviceId) {
        try {
          return await navigator.mediaDevices.getUserMedia({
            video: { deviceId: { exact: preJoinCameraDeviceId } },
            audio: audioConstraints,
          })
        } catch (e) {
          log("Saved camera device unavailable, falling back to default camera:", e?.message || e)
        }
      }

      try {
        return await navigator.mediaDevices.getUserMedia({ video: true, audio: audioConstraints })
      } catch (e) {
        log("Camera unavailable, joining audio-only:", e?.message || e)
        return navigator.mediaDevices.getUserMedia({ video: false, audio: audioConstraints })
      }
    }

    localStream = await getLocalStreamWithFallback()
    const hasVideoTrack = !!getVideoTrack()

    preferredCameraDeviceId = preJoinCameraDeviceId || null
    pendingInitialCameraRecovery = preJoinCameraOn && !hasVideoTrack

    if (hasVideoTrack) {
      const localSettings = getVideoTrack()?.getSettings?.() || {}
      currentVideoDeviceId = localSettings.deviceId || currentVideoDeviceId
    }

    startAudioMeterForPeer("local", localStream)
    stageVideo.srcObject = localStream
    stageVideo.play?.().catch(() => { })
    setStageMeta("You", hasVideoTrack ? "camera" : "audio only")
    renderLocalTile(localStream)

    isCamOff = !hasVideoTrack
    setButton("btnCam", hasVideoTrack ? "🎥" : "🚫", false)

    await updateFlipButtonVisibility()

    wsSend("createTransport", { direction: "recv" })
    wsSend("createTransport", { direction: "send" })
  }

  async function ensureCameraTrackAndProducer({ preferredDeviceId = null, reason = "manual" } = {}) {
    if (!localStream) return false
    if (!sendTransport) return false
    if (cameraRecoveryInProgress) return false

    cameraRecoveryInProgress = true
    try {
      const constraints = preferredDeviceId
        ? { video: { deviceId: { exact: preferredDeviceId } }, audio: false }
        : { video: true, audio: false }

      let cameraStream = null
      try {
        cameraStream = await navigator.mediaDevices.getUserMedia(constraints)
      } catch (e) {
        if (preferredDeviceId) {
          log("Preferred camera unavailable, falling back to default camera:", e?.message || e)
          cameraStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
        } else {
          throw e
        }
      }

      const newTrack = cameraStream?.getVideoTracks?.()[0] || null
      if (!newTrack) return false

      const oldTracks = localStream.getVideoTracks()
      for (const track of oldTracks) {
        localStream.removeTrack(track)
        try { track.stop() } catch { }
      }
      localStream.addTrack(newTrack)

      const settings = newTrack.getSettings?.() || {}
      currentVideoDeviceId = settings.deviceId || currentVideoDeviceId

      if (camProducer) {
        await camProducer.replaceTrack({ track: newTrack })
        try { await camProducer.resume() } catch { }
      } else {
        camProducer = await sendTransport.produce({
          track: newTrack,
          appData: { mediaTag: "cam" },
          paused: true,
        })
        if (E2EE.enabled) e2eeAttachToProducer(camProducer)
        await camProducer.resume()
      }

      const localTile = tiles.get("local")
      if (localTile?.videoEl) {
        localTile.videoEl.srcObject = localStream
        localTile.videoEl.play?.().catch(() => { })
      }

      if (pinnedTileId === "local") {
        stageVideo.srcObject = localStream
        stageVideo.play?.().catch(() => { })
        setStageMeta("You", "camera")
      }

      isCamOff = false
      pendingInitialCameraRecovery = false
      setButton("btnCam", "🎥")
      log(`Camera producer ready (${reason})`)
      return true
    } catch (e) {
      log(`Could not start camera (${reason}):`, e?.message || e)
      return false
    } finally {
      cameraRecoveryInProgress = false
    }
  }

  async function join() {
    const roomId = getRoomId()
    if (!roomId) {
      location.href = "/lobby.html"
      return
    }


    if (roomPill) roomPill.textContent = `room: ${roomId}`
    log(`E2EE mode: ${E2EE.enabled ? "enabled" : "disabled"}`)

    ws = new WebSocket(`wss://${location.host}?room=${encodeURIComponent(roomId)}`)
    ws.onopen = () => log("WS connected")

    ws.onmessage = async (ev) => {
      const msg = JSON.parse(ev.data)

      switch (msg.action) {
        case "welcome":
          peerId = msg.peerId
          log("peerId:", peerId)
          break

        case "e2ee:publishKeyAck":
          // server acked our pubkey
          if (msg.data?.epoch) E2EE.epoch = msg.data.epoch
          break

        case "e2ee:peerKey": {
          // another peer published their identity pubkey
          try {
            const { peerId: pid, pub, epoch } = msg.data || {}
            if (!pid || !pub) break
            if (epoch) E2EE.epoch = epoch

            const k = await e2eeImportRemotePubKey(pub)
            E2EE.remoteIdKeys.set(pid, k)

            // Immediately send our senderKey to this peer (so they can decrypt our media)
            await e2eeSendMySenderKeyToPeer(pid)
          } catch (e) {
            log("E2EE peerKey error:", e?.message || e)
          }
          break
        }

        case "e2ee:keys": {
          // list of peers' public keys
          try {
            const { epoch, keys } = msg.data || {}
            if (epoch) E2EE.epoch = epoch
            for (const item of keys || []) {
              const pid = item?.peerId
              const pub = item?.pub
              if (!pid || !pub) continue
              const k = await e2eeImportRemotePubKey(pub)
              E2EE.remoteIdKeys.set(pid, k)

              // send our senderKey to each known peer
              await e2eeSendMySenderKeyToPeer(pid)
            }
          } catch (e) {
            log("E2EE keys error:", e?.message || e)
          }
          break
        }

        case "e2ee:senderKey": {
          try {
            const { fromPeerId, blob, epoch } = msg.data || {}
            if (epoch) E2EE.epoch = epoch
            if (fromPeerId && blob) await e2eeReceiveSenderKey(fromPeerId, blob)
          } catch (e) {
            log("E2EE senderKey error:", e?.message || e)
          }
          break
        }

        case "e2ee:epoch": {
          // epoch rotated (optional). For now we just note it.
          if (msg.data?.epoch) E2EE.epoch = msg.data.epoch
          break
        }

        case "e2ee:peerKeyGone": {
          const pid = msg.data?.peerId
          if (pid) {
            E2EE.remoteIdKeys.delete(pid)
            E2EE.remoteSenderKeys.delete(pid)
          }
          break
        }

        case "routerRtpCapabilities":
          await loadDevice(msg.data)
          log("Device loaded ✅")
          await startMediaAndTransports()
          break

        case "transportCreated":
          await onTransportCreated(msg.data)
          break

        // case "newProducer":
        //   log("newProducer:", msg.data)
        //   enqueueConsume(msg.data.producerId, msg.data.mediaTag)
        //   break

        case "newProducer":
          enqueueConsume(msg.data.producerId, msg.data.mediaTag, msg.data.peerId || null, msg.data.byName || msg.data.peerName || null)
          break

        case "producersList": {
          const list = msg.data?.producers || []
          for (const p of list) enqueueConsume(p.producerId, p.mediaTag, p.peerId || null, p.byName || p.peerName || null)
          break
        }


        // case "producersList":
        //   const list = msg.data?.producers || []
        //   for (const p of list) {
        //     if (!consumedProducerIds.has(p.producerId)) enqueueConsume(p.producerId, p.mediaTag)
        //   }
        //   // for (const pid of msg.data.producerIds) enqueueConsume(pid)
        //   break

        case "consumed":
          await onConsumed(msg.data)
          break

        case "producerClosed": {
          const pid = msg.data.producerId

          const meta = producerMeta.get(pid)
          const mediaTag = meta?.mediaTag

          // ✅ remove tile for screen share ONLY (or remove all if you prefer)
          if (mediaTag === "screen") {
            removeTile(pid)
          } else {
            // if camera producer closes because peer left, you may want to remove too
            removeTile(pid)
          }

          producerMeta.delete(pid)

          // cleanup audio elements
          const a = audioEls.get(pid)
          if (a) {
            a.srcObject = null
            a.remove()
            audioEls.delete(pid)
          }

          // close consumers for that producer
          for (const [cid, c] of consumers.entries()) {
            if (c.producerId === pid) {
              try { c.close() } catch (e) { log("Error closing consumer:", e) }
              consumers.delete(cid)
            }
          }


          if (meta?.mediaTag === "mic" && meta?.ownerPeerId) {
            const stop = peerMeters.get(meta.ownerPeerId)
            if (stop) stop()
            peerMeters.delete(meta.ownerPeerId)
            peerAudioLevels.delete(meta.ownerPeerId)
            updateActiveSpeaker()
          }

          break
        }


        case "consumeError":
          log("consumeError:", msg.data)
          if (msg.data?.producerId) {
            const failedProducerId = msg.data.producerId
            consumedProducerIds.delete(failedProducerId)
            pendingProducers.add(failedProducerId)
            const nextTry = (consumeRetryCount.get(failedProducerId) || 0) + 1
            consumeRetryCount.set(failedProducerId, nextTry)
            if (nextTry <= 4) {
              setTimeout(() => {
                flushConsumeQueue().catch((e) => log("consume retry failed:", e?.message || e))
              }, 350 * nextTry)
            }
          }
          break

        case "error":
          log("ERROR:", msg.data)
          break

        case "recordingStatus": {
          const { isRecording, byPeerId, byName } = msg.data || {}
          if (!byPeerId) break

          if (isRecording) {
            remoteRecordingPeers.set(byPeerId, byName || "Someone")
            log(`⚠️ ${byName || "Someone"} started recording`)
            setRecordingDotsForPeer(byPeerId, true)
          } else {
            remoteRecordingPeers.delete(byPeerId)
            log(`✅ ${byName || "Someone"} stopped recording`)
            setRecordingDotsForPeer(byPeerId, false)
          }

          updateRecBanner()
          break
        }

        case "chat": {
          const { text, from, ts, fromPeerId } = msg.data || {}
          addChatMessage({ from: from || 'Peer', text: text || '', ts, fromPeerId })
          break
        }




        default:
          break
      }
    }

    await onceWsReady(ws)
    // send local display name to server if provided in lobby
    try {
      const chosenName = (getDisplayName() || "").trim()

      if (chosenName) wsSend("setName", { name: chosenName })
    } catch (e) {
      log("setName failed:", e?.message || e)
    }

    // E2EE handshake (best-effort, no impact if unsupported)
    try {
      await e2eeInit()
      if (E2EE.enabled && E2EE.pubJwkB64) {
        wsSend("e2ee:publishKey", { pub: E2EE.pubJwkB64, algo: E2EE.algo })
        wsSend("e2ee:getKeys", {})
      }
    } catch (e) {
      log("E2EE init failed:", e?.message || e)
    }

    wsSend("getRouterRtpCapabilities")
  }


  function waitForAction(action, matchFn, timeoutMs = 5000) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => reject(new Error(`timeout waiting ${action}`)), timeoutMs)
      const handler = (ev) => {
        const m = JSON.parse(ev.data)
        if (m.action === action && (!matchFn || matchFn(m))) {
          clearTimeout(t)
          ws.removeEventListener("message", handler)
          resolve(m)
        }
      }
      ws.addEventListener("message", handler)
    })
  }

  async function onTransportCreated(t) {
    if (!device) return

    if (t.direction === "send") {
      const sendTransportConfig = E2EE.enabled
        ? { ...t, additionalSettings: { encodedInsertableStreams: true } }
        : t
      sendTransport = device.createSendTransport(sendTransportConfig)

      sendTransport.on("connect", async ({ dtlsParameters }, cb, eb) => {
        try {
          wsSend("connectTransport", { transportId: sendTransport.id, dtlsParameters })
          await waitForAction("transportConnected", (m) => m.data.transportId === sendTransport.id)
          cb()
        } catch (e) {
          eb(e)
        }
      })

      sendTransport.on("produce", ({ kind, rtpParameters, appData }, cb, eb) => {
        const requestId = cryptoRandomId()

        wsSend("produce", {
          transportId: sendTransport.id,
          kind,
          rtpParameters,
          appData: appData || {},
          requestId,
        })

        const handler = (ev) => {
          const m = JSON.parse(ev.data)
          if (m.action === "produced" && m.data?.requestId === requestId) {
            ws.removeEventListener("message", handler)
            cb({ id: m.data.producerId })
          }
        }
        ws.addEventListener("message", handler)
      })

      const audioTrack = getAudioTrack()
      const videoTrack = getVideoTrack()

      // if (audioTrack) micProducer = await sendTransport.produce({ track: audioTrack, appData: { mediaTag: "mic" },paused: true, })
      // if (videoTrack) camProducer = await sendTransport.produce({ track: videoTrack, appData: { mediaTag: "cam" } })

      if (audioTrack) {
        micProducer = await sendTransport.produce({
          track: audioTrack,
          appData: { mediaTag: "mic" },
          paused: true,
        })

        // ✅ attach encryption BEFORE resume
        if (E2EE.enabled) e2eeAttachToProducer(micProducer)

        await micProducer.resume()
      }

      if (videoTrack) {
        camProducer = await sendTransport.produce({
          track: videoTrack,
          appData: { mediaTag: "cam" },
          paused: true,
        })

        // ✅ attach encryption BEFORE resume
        if (E2EE.enabled) e2eeAttachToProducer(camProducer)

        await camProducer.resume()
      }




      // E2EE: attach encryption to outgoing producers (best-effort)
      try {
        if (E2EE.enabled) {
          if (micProducer) e2eeAttachToProducer(micProducer)
          if (camProducer) e2eeAttachToProducer(camProducer)
        }
      } catch (e) {
        log("E2EE attach producers failed:", e?.message || e)
      }


      if (pendingInitialCameraRecovery && !camProducer) {
        await ensureCameraTrackAndProducer({ preferredDeviceId: preferredCameraDeviceId, reason: "initial-recovery" })
      }

      wsSend("getProducers")
      log("Send transport ready + produced tracks")
    }

    if (t.direction === "recv") {
      const recvTransportConfig = E2EE.enabled
        ? { ...t, additionalSettings: { encodedInsertableStreams: true } }
        : t
      recvTransport = device.createRecvTransport(recvTransportConfig)


      recvTransport.on("connect", async ({ dtlsParameters }, cb, eb) => {
        try {
          wsSend("connectTransport", { transportId: recvTransport.id, dtlsParameters })
          await waitForAction("transportConnected", (m) => m.data.transportId === recvTransport.id)
          cb()
        } catch (e) {
          eb(e)
        }
      })

      log("Recv transport ready")

      // ✅ consume anything that arrived early
      flushConsumeQueue()
    }
  }

  async function consumeProducer(producerId) {
    if (!recvTransport || !device) return

    wsSend("consume", {
      transportId: recvTransport.id,
      producerId,
      rtpCapabilities: device.rtpCapabilities,
    })
  }

  async function onConsumed({ producerId, id, kind, rtpParameters }) {
    const consumer = await recvTransport.consume({
      id,
      producerId,
      kind,
      rtpParameters,
    })

    // ✅ keep consumer alive
    consumers.set(consumer.id, consumer)

    // E2EE: attach decrypt transform ASAP (uses producerMeta.ownerPeerId)
    try {
      const meta = producerMeta.get(producerId)
      const fromPeerId = meta?.ownerPeerId || null
      if (E2EE.enabled && fromPeerId) e2eeAttachToConsumer(consumer, fromPeerId)
    } catch (e) {
      log("E2EE attach consumer failed:", e?.message || e)
    }

    const stream = new MediaStream()
    stream.addTrack(consumer.track)

    consumedProducerIds.add(producerId)
    pendingProducers.delete(producerId)
    consumeRetryCount.delete(producerId)

    log("track state:", {
      kind,
      readyState: consumer.track.readyState,
      muted: consumer.track.muted,
      enabled: consumer.track.enabled,
    })

    if (kind === "audio") {
      const meta = producerMeta.get(producerId)
      const ownerPeerId = meta?.ownerPeerId || "unknown"
      if (ownerPeerId) {
        startAudioMeterForPeer(ownerPeerId, stream)
      }
      let a = audioEls.get(producerId)
      if (!a) {
        a = document.createElement("audio")
        a.autoplay = true
        a.playsInline = true
        a.id = `audio-${producerId}`
        a.style.display = "none"
        document.body.appendChild(a)
        audioEls.set(producerId, a)
      }
      a.srcObject = stream

      wsSend("resume", { consumerId: consumer.id })
      log("consuming audio from", producerId)
      return
    }

    wsSend("resume", { consumerId: consumer.id })

    const meta = producerMeta.get(producerId)
    const mediaTag = meta?.mediaTag || "video"

    // VIDEO
    if (!tiles.has(producerId)) {
      // createTile({
      //   tileId: producerId,
      //   name: "Peer",
      //   tag: "video",
      //   stream,
      //   mutedDot: false,

      // })

      const ownerName = meta?.ownerName || "Peer"
      createTile({
        tileId: producerId,
        name: ownerName,
        tag: mediaTag === "screen" ? "screen" : "camera",
        stream,
        mutedDot: false,
      })


      if (pinnedTileId === "local") {
        pinnedTileId = producerId
        stageVideo.srcObject = stream
        // setStageMeta("Peer", "video")
        setStageMeta("Peer", mediaTag === "screen" ? "screen" : "camera")
        stageVideo.play?.().catch(() => { })
      }
    } else {
      const t = tiles.get(producerId)
      t.stream = stream
      t.videoEl.srcObject = stream
      t.videoEl.play?.().catch(() => { })
    }

    log("consuming video from", producerId)

    const videoTrack = consumer.track
    if (videoTrack?.kind === "video") {
      setTimeout(() => {
        const current = consumers.get(consumer.id)
        if (!current) return
        const retries = consumeRetryCount.get(producerId) || 0
        if (videoTrack.readyState === "live" && videoTrack.muted && retries < 3) {
          consumeRetryCount.set(producerId, retries + 1)
          consumedProducerIds.delete(producerId)
          pendingProducers.add(producerId)
          try { current.close() } catch {}
          consumers.delete(consumer.id)
          flushConsumeQueue().catch((e) => log("video stall retry failed:", e?.message || e))
        }
      }, 2200)
    }
  }

  /* ---------------- screen share ---------------- */

  async function startScreenShare() {
    if (!sendTransport) return log("Join first")

    try {
      screenStream = await navigator.mediaDevices.getDisplayMedia({
        video: {
          frameRate: { ideal: 30, max: 60 },
          cursor: "always"
        },
        audio: false
      })
      const screenTrack = screenStream.getVideoTracks()[0]

      // screenProducer = await sendTransport.produce({ track: screenTrack })
      screenProducer = await sendTransport.produce({
        track: screenTrack,
        appData: { mediaTag: "screen" },
        paused: true,
      })

      if (E2EE.enabled && screenProducer) e2eeAttachToProducer(screenProducer)

      await screenProducer.resume()

      // E2EE: encrypt screen share too
      try {
        if (E2EE.enabled && screenProducer) e2eeAttachToProducer(screenProducer)
      } catch (e) {
        log("E2EE attach screen producer failed:", e?.message || e)
      }


      if (pinnedTileId === "local") {
        stageVideo.srcObject = screenStream
        setStageMeta("You", "screen")
        stageVideo.play?.().catch(() => { })
      }

      isScreenShared = true
      setButton("btnShareToggle", "⛔") // stop icon
      document.getElementById("btnShareToggle")?.setAttribute("title", "Stop Share")

      log("Screen sharing started")

      screenTrack.onended = () => stopScreenShare()
    } catch (e) {
      log("Screen share failed:", e?.message || e)
      isScreenShared = false
      setButton("btnShareToggle", "🖥️")
      document.getElementById("btnShareToggle")?.setAttribute("title", "Share Screen")
    }
  }


  function stopScreenShare() {
    try {
      if (screenProducer) {
        // Notify server to close and broadcast to peers
        wsSend("closeProducer", { producerId: screenProducer.id })
        screenProducer.close()
        screenProducer = null
      }
      if (screenStream) {
        screenStream.getTracks().forEach((t) => t.stop())
        screenStream = null
      }

      if (pinnedTileId === "local" && localStream) {
        stageVideo.srcObject = localStream
        setStageMeta("You", "camera")
        stageVideo.play?.().catch(() => { })
      }

      isScreenShared = false
      setButton("btnShareToggle", "🖥️")
      document.getElementById("btnShareToggle")?.setAttribute("title", "Share Screen")

      log("Screen sharing stopped")
    } catch (e) {
      log("Stop share error:", e?.message || e)
    }
  }


  async function flipCamera() {
    if (!localStream) return log("Join first")
    if (isCamOff) return log("Camera is OFF")

    try {
      // Toggle mode
      facingMode = facingMode === "user" ? "environment" : "user"

      // Try get stream using facingMode
      const s = await getCameraStream({ facingMode })
      const newTrack = s.getVideoTracks()[0]

      // Save deviceId (optional, helpful on some devices)
      const settings = newTrack.getSettings?.() || {}
      currentVideoDeviceId = settings.deviceId || currentVideoDeviceId

      // Replace localStream's video track
      const oldTracks = localStream.getVideoTracks()
      for (const t of oldTracks) {
        localStream.removeTrack(t)
        try { t.stop() } catch { }
      }
      localStream.addTrack(newTrack)

      // Update producer without creating a new producerId
      if (camProducer) {
        await camProducer.replaceTrack({ track: newTrack })
        try { await camProducer.resume() } catch { }
      } else {
        // should happen only once right after join
        camProducer = await sendTransport.produce({ track: newTrack, appData: { mediaTag: "cam" } })
      }

      // Update stage + local tile
      stageVideo.srcObject = localStream
      stageVideo.play?.().catch(() => { })

      const localTile = tiles.get("local")
      if (localTile?.videoEl) {
        localTile.videoEl.srcObject = localStream
        localTile.videoEl.play?.().catch(() => { })
      }

      log("Camera flipped:", facingMode)
    } catch (e) {
      // If facingMode fails (some Android devices), fallback to device enumeration approach
      log("Flip failed (facingMode). Trying deviceId fallback...", e?.message || e)

      try {
        const devices = await navigator.mediaDevices.enumerateDevices()
        const cams = devices.filter((d) => d.kind === "videoinput")

        if (cams.length < 2) {
          log("Only one camera found. Flip not available.")
          return
        }

        // Pick next device id
        const idx = Math.max(0, cams.findIndex((c) => c.deviceId === currentVideoDeviceId))
        const next = cams[(idx + 1) % cams.length]

        const s2 = await getCameraStream({ deviceId: next.deviceId })
        const newTrack2 = s2.getVideoTracks()[0]
        currentVideoDeviceId = next.deviceId

        const oldTracks = localStream.getVideoTracks()
        for (const t of oldTracks) {
          localStream.removeTrack(t)
          try { t.stop() } catch { }
        }
        localStream.addTrack(newTrack2)

        if (camProducer) await camProducer.replaceTrack({ track: newTrack2 })

        stageVideo.srcObject = localStream
        stageVideo.play?.().catch(() => { })

        const localTile = tiles.get("local")
        if (localTile?.videoEl) localTile.videoEl.srcObject = localStream

        log("Camera flipped by deviceId:", next.label || next.deviceId)
      } catch (e2) {
        log("Flip fallback failed:", e2?.message || e2)
      }
    }
  }

  function isMobileDevice() {
    // Check User Agent for mobile/tablet indicators
    const userAgent = navigator.userAgent.toLowerCase()
    const mobilePatterns = /android|webos|iphone|ipad|ipod|blackberry|iemobile|opera mini/i

    // Only consider actual mobile/tablet devices, not just narrow viewports
    return mobilePatterns.test(userAgent)
  }

  async function updateFlipButtonVisibility() {
    try {
      const btn = document.getElementById("btnFlipCam")
      if (!btn) return

      // Show flip button if:
      const devices = await navigator.mediaDevices.enumerateDevices()
      const cams = devices.filter(d => d.kind === "videoinput")

      const multipleCameras = cams.length > 1        // 2+ cameras available
      const isMobile = isMobileDevice()               // on mobile device

      btn.style.display = (multipleCameras || isMobile) ? "inline-flex" : "none"
    } catch (e) {
      log("Camera detection failed:", e?.message || e)
    }
  }



  /* ---------------- leave ---------------- */
  async function leave() {
    stopScreenShare()

    const leaveRoomId = getRoomId()
    const leavePeerId = peerId
    if (leaveRoomId && leavePeerId) {
      try {
        await fetch(`/api/rooms/${encodeURIComponent(leaveRoomId)}/leave`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ peerId: leavePeerId, byName: getDisplayName() || null }),
        })
      } catch (e) {
        log("leave API failed:", e?.message || e)
      }
    }

    if (ws) ws.close()
    ws = null

    if (sendTransport) sendTransport.close()
    if (recvTransport) recvTransport.close()

    sendTransport = null
    recvTransport = null

    micProducer = null
    camProducer = null

    if (localStream) {
      localStream.getTracks().forEach((t) => t.stop())
      localStream = null
    }

    for (const id of [...tiles.keys()]) removeTile(id)
    pinnedTileId = "local"

    for (const stop of peerMeters.values()) stop()
    peerMeters.clear()
    peerAudioLevels.clear()
    activeSpeakerPeerId = null

    stageVideo.srcObject = null
    setStageMeta("You", "camera")

    isMuted = false
    isCamOff = false

    remoteRecordingPeers.clear()
    updateRecBanner()

    setButton("btnMute", "🎤", false)
    setButton("btnCam", "🎥", false)
    setButton("btnShareToggle", "🖥️", false)

    log("Left")
    location.href = "/lobby.html"
  }

  /* ---------------- screen recording ---------------- */

  function pickSupportedMimeType() {
    const candidates = [
      "video/webm;codecs=vp9,opus",
      "video/webm;codecs=vp8,opus",
      "video/webm;codecs=opus",
      "video/webm",
    ]
    return candidates.find((t) => MediaRecorder.isTypeSupported(t)) || ""
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
  }

  // async function uploadToS3(blob, filename) {
  //   try {
  //     console.log('Preparing to upload recording to S3:', { filename, blob,size: blob.size, type: blob.type })
  //     const formData = new FormData()
  //     formData.append("file", blob, filename)
  //     formData.append("path", `conference-recordings/${filename}`)

  //     const uploadRes = await fetch('http://localhost:8000/upload-file-direct', {
  //       method: 'POST',
  //       body: formData,
  //     })

  //     if (!uploadRes.ok) {
  //       const err = await uploadRes.json()
  //       throw new Error(err?.error || `Upload failed: ${uploadRes.statusText}`)
  //     }

  //     const result = await uploadRes.json()
  //     const key = result.key || result.s3Key || filename

  //     log('✅ Recording uploaded to S3:', key)
  //     return { success: true, key }
  //   } catch (e) {
  //     log('S3 upload error:', e?.message || e)
  //     return { success: false, error: e?.message || e }
  //   }
  // }


  async function startScreenRecording() {
    try {
      if (recRecorder) return log("Recording already running")

      // Capture screen (and optionally system audio if user allows)
      recStream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 30 },
        audio: true, // browser will show "Share audio" checkbox (Chrome/Edge)
      })

      const mimeType = pickSupportedMimeType()
      recChunks = []
      recStartTs = Date.now()

      recRecorder = new MediaRecorder(recStream, mimeType ? { mimeType } : undefined)
      console.log("Starting recording with MIME type:", recRecorder.mimeType)
      console.log("Recorder state:", recRecorder)

      recRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) recChunks.push(e.data)
      }

      recRecorder.onerror = (e) => log("Recorder error:", e?.error?.message || e)

      recRecorder.onstop = async () => {
        const usedType = recRecorder?.mimeType || "video/webm"
        const blob = new Blob(recChunks, { type: usedType })
        const dt = new Date(recStartTs || Date.now())
        const name = `screen-recording-${dt.toISOString().replace(/[:.]/g, "-")}.webm`

        // Try to upload to S3; fallback to local download
        // const s3Result = await uploadToS3(blob, name)
        // if (!s3Result.success) {
        //   log("S3 upload failed, downloading locally instead")
        //   downloadBlob(blob, name)
        // } else {
        //   log("✅ Recording saved to S3:", s3Result.key)
        // }

        // cleanup
        recChunks = []
        recRecorder = null

        if (recStream) {
          recStream.getTracks().forEach((t) => t.stop())
          recStream = null
        }

        // ✅ reset toggle state + UI
        isRecording = false
        setButton("btnRecToggle", "⏺️", false)
        document.getElementById("btnRecToggle")?.setAttribute("title", "Start Recording")

        wsSend("recordingStatus", { isRecording: false, byName: "Peer" })
        log("Recording saved:", name)
      }

      // If user stops sharing screen from browser UI, stop recording automatically
      const vTrack = recStream.getVideoTracks()[0]
      if (vTrack) vTrack.onended = () => stopScreenRecording()

      recRecorder.start(500) // gather chunks every 500ms for smoother delivery (@ 30fps)

      // ✅ set toggle state + UI
      isRecording = true
      setButton("btnRecToggle", "⏹️", false)
      document.getElementById("btnRecToggle")?.setAttribute("title", "Stop Recording")

      wsSend("recordingStatus", { isRecording: true, byName: "Peer" })
      log("Screen recording started", { mimeType: recRecorder.mimeType })
    } catch (e) {
      log("Screen recording failed:", e?.message || e)

      // cleanup in case partially created
      try {
        recStream?.getTracks()?.forEach((t) => t.stop())
      } catch { }
      recStream = null
      recRecorder = null

      // ✅ reset toggle state + UI
      isRecording = false
      setButton("btnRecToggle", "⏺️", false)
      document.getElementById("btnRecToggle")?.setAttribute("title", "Start Recording")
    }
  }

  function stopScreenRecording() {
    try {
      if (!recRecorder) {
        // ✅ ensure UI stays consistent
        isRecording = false
        setButton("btnRecToggle", "⏺️", false)
        document.getElementById("btnRecToggle")?.setAttribute("title", "Start Recording")
        return log("No active recording")
      }

      recRecorder.stop()
      log("Stopping recording...")
    } catch (e) {
      log("Stop recording error:", e?.message || e)

      // ✅ reset UI on error
      isRecording = false
      setButton("btnRecToggle", "⏺️", false)
      document.getElementById("btnRecToggle")?.setAttribute("title", "Start Recording")
    }
  }


  const infoOverlay = document.getElementById("infoOverlay")
  const infoBody = document.getElementById("infoBody")

  let isInfoOpen = false

  function setInfoOpen(on) {
    isInfoOpen = !!on
    if (infoOverlay) infoOverlay.style.display = isInfoOpen ? "block" : "none"
  }

  function wsStateLabel() {
    if (!ws) return "none"
    switch (ws.readyState) {
      case 0: return "CONNECTING"
      case 1: return "OPEN"
      case 2: return "CLOSING"
      case 3: return "CLOSED"
      default: return String(ws.readyState)
    }
  }

  function trackSummary(track) {
    if (!track) return "none"
    const s = track.getSettings?.() || {}
    const parts = []
    if (track.kind === "video") {
      if (s.width && s.height) parts.push(`${s.width}x${s.height}`)
      if (s.frameRate) parts.push(`${Math.round(s.frameRate)}fps`)
      if (s.facingMode) parts.push(s.facingMode)
    }
    return `${track.readyState}/${track.enabled ? "on" : "off"} ${parts.join(" ")}`.trim()
  }

  function renderInfoOverlay() {
    if (!infoBody || !isInfoOpen) return

    const a = getAudioTrack()
    const v = getVideoTrack()
    const aSettings = a?.getSettings?.() || {}
    const vSettings = v?.getSettings?.() || {}
    const remotePeerCount = tiles.size - (tiles.has("local") ? 1 : 0)

    const rows = [
      // ---- Connection Info ----
      ["ROOM & CONNECTION", ""],
      ["room", getRoomId()],
      ["peerId", peerId || "-"],
      ["ws", wsStateLabel()],
      ["remote peers", String(remotePeerCount)],
      ["active speaker", activeSpeakerPeerId?.substring(0, 8) || "none"],

      // ---- Transports ----
      ["TRANSPORTS", ""],
      ["sendTransport", sendTransport ? "ready" : "none"],
      ["recvTransport", recvTransport ? "ready" : "none"],

      // ---- Local Media ----
      ["LOCAL MEDIA", ""],
      ["mic", isMuted ? "🔇 muted" : "🎤 on"],
      ["cam", isCamOff ? "📹 off" : "📹 on"],
      ["screenShare", isScreenShared ? "🖥️ active" : "🖥️ off"],
      ["recording", isRecording ? "⏹️ active" : "⏺️ off"],

      // ---- Audio Details ----
      ["AUDIO", ""],
      ["track state", a ? `${a.readyState}/${a.enabled ? "on" : "off"}` : "none"],
      ["sampleRate", aSettings.sampleRate ? `${aSettings.sampleRate}Hz` : "-"],
      ["channels", aSettings.channelCount ? String(aSettings.channelCount) : "-"],
      ["echoCancellation", aSettings.echoCancellation !== undefined ? String(aSettings.echoCancellation) : "-"],

      // ---- Video Details ----
      ["VIDEO", ""],
      ["track state", v ? `${v.readyState}/${v.enabled ? "on" : "off"}` : "none"],
      ["resolution", vSettings.width && vSettings.height ? `${vSettings.width}x${vSettings.height}` : "-"],
      ["frameRate", vSettings.frameRate ? `${Math.round(vSettings.frameRate)}fps` : "-"],
      ["facingMode", vSettings.facingMode || "-"],
      ["resizeMode", vSettings.resizeMode || "-"],

      // ---- Media Producers/Consumers ----
      ["MEDIA", ""],
      ["local producers", String([micProducer, camProducer, screenProducer].filter(Boolean).length)],
      ["remote consumers", String(consumers.size)],
      ["consumed producers", String(consumedProducerIds.size)],
      ["pending producers", String(pendingProducers.size)],
      ["audio elements", String(audioEls.size)],

      // ---- Tiles/Grid ----
      ["PARTICIPANTS", ""],
      ["total tiles", String(tiles.size)],
      ["pinned tile", pinnedTileId],
      ["audio meters", String(peerMeters.size)],

      // ---- Recording Info ----
      ["RECORDING", ""],
      ["status", isRecording ? "recording..." : "idle"],
      ["chunks", String(recChunks.length)],
      ["duration", recStartTs ? `${Math.round((Date.now() - recStartTs) / 1000)}s` : "-"],
    ]

    infoBody.innerHTML = rows
      .map(([k, val]) => {
        if (val === "") {
          // Section header
          return `<div class="info-section">${k}</div>`
        }
        return `
        <div class="info-row">
          <div class="info-key">${k}</div>
          <div class="info-val"><span class="info-pill">${String(val)}</span></div>
        </div>
      `
      })
      .join("")
  }






  /* ---------------- UI wiring ---------------- */

  const btnJoinEl = document.getElementById("btnJoin")
  if (btnJoinEl) {
    btnJoinEl.onclick = () => {
      location.href = "/lobby.html"
    }
  }

  document.getElementById("btnLeave").onclick = () => leave()

  document.getElementById("btnMute").onclick = () => {
    if (!localStream) return log("Join first")
    isMuted = !isMuted
    const track = getAudioTrack()
    if (track) track.enabled = !isMuted
    setButton("btnMute", isMuted ? "🔇" : "🎤")
    log(isMuted ? "Mic muted" : "Mic unmuted")
  }

  document.getElementById("btnCam").onclick = async () => {
    if (!localStream) return log("Join first")



    // TURN OFF
    if (!isCamOff) {
      isCamOff = true

      const track = getVideoTrack()
      if (track) track.enabled = false   // ✅ don’t stop() to avoid producer churn

      if (camProducer) {
        try { await camProducer.pause() } catch { }
      }

      setButton("btnCam", "🚫")
      log("Camera OFF (paused)")
      return
    }


    // TURN ON
    try {
      const ok = await ensureCameraTrackAndProducer({
        preferredDeviceId: currentVideoDeviceId || preferredCameraDeviceId || null,
        reason: "camera-toggle",
      })
      if (ok) log("Camera ON")
    } catch (e) {
      log("Could not re-enable camera:", e?.message || e)
    }




  }



  document.getElementById("btnShareToggle").onclick = () => {
    if (!localStream) return log("Join first")
    isScreenShared ? stopScreenShare() : startScreenShare()
  }

  document.getElementById("btnRecToggle").onclick = () => {
    if (!localStream) return log("Join first")
    isRecording ? stopScreenRecording() : startScreenRecording()
  }



  document.getElementById("btnInvite").onclick = async () => {
    try {
      const roomId = getRoomId()
      if (!roomId) {
        location.href = "/lobby.html"
        return
      }
      const url = new URL(location.href)
      url.searchParams.set("room", roomId)

      await navigator.clipboard.writeText(url.toString())
      log("Invite link copied:", url.toString())
    } catch {
      log("Clipboard blocked. Copy manually:", location.href)
    }
  }

  document.getElementById("btnFlipCam").onclick = () => flipCamera()

  document.getElementById("btnInfo").onclick = () => {
    setInfoOpen(!isInfoOpen)
    renderInfoOverlay()
  }

  document.getElementById("btnInfoClose").onclick = () => setInfoOpen(false)

  setInterval(() => {
    renderInfoOverlay()
  }, 1000)



  // Expose for debugging
  window.mediasoupClient = mediasoupClient
  console.log("mediasoup-client loaded", mediasoupClient)
}
/* ---------------- on page load ---------------- */