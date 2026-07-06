// client/client.chime.js
// Vanilla Chime client that reuses the SAME UI DOM as mediasoup client.

// Chime SDK via ESM CDN (no bundler needed)
import {
  ConsoleLogger,
  DefaultDeviceController,
  DefaultMeetingSession,
  LogLevel,
  MeetingSessionConfiguration,
} from "https://esm.sh/amazon-chime-sdk-js@3.0.0?bundle";
import { createMultipartUploader } from "./recording.multipart.js";

export function startChimeClient() {
  // ---------------- DOM (same ids as mediasoup UI) ----------------
  const stageVideo = document.getElementById("stageVideo");
  const stageName = document.getElementById("stageName");
  const stageTag = document.getElementById("stageTag");
  const stageInfo = document.getElementById("stageInfo");
  const countPill = document.getElementById("countPill");
  const tilesEl = document.getElementById("tiles");
  const logEl = document.getElementById("log");

  const chatPanel = document.getElementById("chatPanel");
  const chatList = document.getElementById("chatList");
  const chatInput = document.getElementById("chatInput");
  const chatSend = document.getElementById("chatSend");

  const lobby = document.getElementById("lobby");
  const lobbyName = document.getElementById("lobbyName");
  const lobbyInput = document.getElementById("lobbyInput");
  const lobbyError = document.getElementById("lobbyError");
  const lobbyCreate = document.getElementById("lobbyCreate");
  const lobbyJoin = document.getElementById("lobbyJoin");

  const btnLeave = document.getElementById("btnLeave");
  const btnJoin = document.getElementById("btnJoin");
  const btnMute = document.getElementById("btnMute");
  const btnCam = document.getElementById("btnCam");
  const btnFlipCam = document.getElementById("btnFlipCam");
  const btnShareToggle = document.getElementById("btnShareToggle");
  const btnRecToggle = document.getElementById("btnRecToggle");
  const btnToggleChat = document.getElementById("btnToggleChat");
  const btnInvite = document.getElementById("btnInvite");
  const btnInfo = document.getElementById("btnInfo");
  const btnInfoClose = document.getElementById("btnInfoClose");
  const infoOverlay = document.getElementById("infoOverlay");
  const infoBody = document.getElementById("infoBody");
  const toastContainer = document.getElementById("toastContainer");

  const API_BASE = window.APP_CONFIG?.API_BASE || "";
  const RECORDING_UPLOAD_BASE_URL = window.APP_CONFIG?.RECORDING_UPLOAD_BASE_URL || API_BASE || "";
  const RECORDING_UPLOAD_ENDPOINTS = {
    initiate: window.APP_CONFIG?.RECORDING_UPLOAD_INITIATE_URL || "/api/recordings/initiate-multipart-upload",
    generate: window.APP_CONFIG?.RECORDING_UPLOAD_GENERATE_URL || "/api/recordings/generate-presigned-url",
    complete: window.APP_CONFIG?.RECORDING_UPLOAD_COMPLETE_URL || "/api/recordings/complete-multipart-upload",
  };
  const initialS3BucketName =
    window.APP_CONFIG?.S3_BUCKET ||
    window.APP_CONFIG?.S3Bucket ||
    "";
  const SIGNALING_URL =
    window.APP_CONFIG?.SIGNALING_URL ||
    `wss://${location.host}`; // same server, same certs

  // ---------------- helpers ----------------
  const log = (...a) => {
    const s = a.map((x) => (typeof x === "string" ? x : JSON.stringify(x))).join(" ");
    console.log("[chime]", s);
    if (logEl) logEl.textContent += s + "\n";
  };

  const setInfo = (s) => {
    if (stageInfo) stageInfo.textContent = s;
  };

  const setCount = (n) => {
    if (countPill) countPill.textContent = String(n);
  };

  const setStageMeta = ({ name = "-", tag = "-" } = {}) => {
    if (stageName) stageName.textContent = name;
    if (stageTag) stageTag.textContent = tag;
  };

  function iconHtml(iconClass) {
    return `<i class="${iconClass}"></i>`;
  }

  function setControlIcon(btnEl, iconClass) {
    if (!btnEl) return;
    btnEl.innerHTML = iconHtml(iconClass);
  }

  const getRoomFromUrl = () => {
    const u = new URL(location.href);
    const rid = (u.searchParams.get("room") || "").trim().toUpperCase();
    return rid || null;
  };

  async function post(path, body) {
    const res = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data?.error || res.statusText);
    return data;
  }

  const { uploadRecordingMultipart } = createMultipartUploader({
    apiBase: API_BASE,
    uploadBaseUrl: RECORDING_UPLOAD_BASE_URL,
    endpoints: RECORDING_UPLOAD_ENDPOINTS,
    initialS3BucketName,
    fetchImpl: fetch,
  });

  function addChatLine({ from, text, ts }) {
    if (!chatList) return;
    const row = document.createElement("div");
    row.className = "chat-msg";
    const t = ts ? new Date(ts).toLocaleTimeString() : "";
    row.innerHTML = `<b>${escapeHtml(from || "Peer")}:</b> ${escapeHtml(text || "")} <span class="chat-ts">${escapeHtml(t)}</span>`;
    chatList.appendChild(row);
    chatList.scrollTop = chatList.scrollHeight;
  }

  function escapeHtml(s) {
    return String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }
  // ---------------- Toast Notification System ----------------
  let toastIdCounter = 0;

  function showToast({ title, message, iconClass = "fa-solid fa-bell", actions = [], duration = 0, closable = false }) {
    console.log("[chime] showToast called:", { title, message, iconClass, actions, duration, closable });
    
    if (!toastContainer) {
      console.error("[chime] Toast container not found in DOM!");
      log("ERROR: Toast container not found");
      return null;
    }

    console.log("[chime] Toast container found, creating toast element");
    const toastId = `toast-${++toastIdCounter}`;
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.id = toastId;

    const header = document.createElement("div");
    header.className = "toast-header";
    header.innerHTML = `<span class="toast-icon">${iconHtml(iconClass)}</span><span>${escapeHtml(title)}</span>`;

    if (closable) {
      const closeBtn = document.createElement("button");
      closeBtn.className = "toast-close";
      closeBtn.type = "button";
      closeBtn.innerHTML = iconHtml("fa-solid fa-xmark");
      closeBtn.onclick = () => removeToast(toastId);
      header.appendChild(closeBtn);
    }

    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = message;

    toast.appendChild(header);
    toast.appendChild(body);

    // Add action buttons if provided
    if (actions.length > 0) {
      const actionsDiv = document.createElement("div");
      actionsDiv.className = "toast-actions";

      actions.forEach(action => {
        const btn = document.createElement("button");
        btn.className = `toast-btn ${action.className || ""}`;
        btn.textContent = action.label;
        btn.onclick = async () => {
          // Disable all buttons while processing
          actionsDiv.querySelectorAll("button").forEach(b => b.disabled = true);
          try {
            if (action.onClick) await action.onClick();
          } catch (e) {
            log("Toast action error:", e?.message || e);
          }
          removeToast(toastId);
        };
        actionsDiv.appendChild(btn);
      });

      toast.appendChild(actionsDiv);
    }

    toastContainer.appendChild(toast);
    console.log(`[chime] Toast ${toastId} added to container`);
    log(`Toast shown: ${title}`);

    // Auto-remove after duration (if not 0)
    if (duration > 0) {
      setTimeout(() => removeToast(toastId), duration);
    }

    return toastId;
  }

  function removeToast(toastId) {
    console.log(`[chime] Removing toast: ${toastId}`);
    const toast = document.getElementById(toastId);
    if (!toast) return;

    toast.classList.add("closing");
    setTimeout(() => {
      if (toast.parentElement) toast.parentElement.removeChild(toast);
    }, 300);
  }
  // ---------------- “common signaling” (chat + recording banner parity) ----------------
  // This reuses your existing WS message types: setName, chat, recordingStatus.
  // It does NOT call mediasoup actions like getRouterRtpCapabilities.
  let chatWs = null;
  let myName = null;
  let roomId = null;  let hostKey = null; // Store host key for approve/reject operations
  let isLeaving = false;
  function openChatWs() {
    if (!roomId) return;
    if (chatWs && (chatWs.readyState === 0 || chatWs.readyState === 1)) return;

    chatWs = new WebSocket(`${SIGNALING_URL}?room=${encodeURIComponent(roomId)}`);

    chatWs.onopen = () => {
      log("WS chat connected");
      if (myName) chatWs.send(JSON.stringify({ action: "setName", data: { name: myName } }));
      // If this is the host, register with hostKey to receive join requests
      if (hostKey) {
        chatWs.send(JSON.stringify({ action: "registerHost", data: { hostKey: hostKey } }));
        log("Registered as host for join requests");
      }
    };

    chatWs.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }

      // Log all incoming WS messages for debugging
      log(`WS message: ${msg.action}`, msg.data);

      if (msg.action === "chat") {
        addChatLine(msg.data || {});
      }

      if (msg.action === "recordingStatus") {
        const { isRecording, byName } = msg.data || {};
        const who = byName || "A participant";
        log("recordingStatus:", msg.data);

        showToast({
          title: isRecording ? "Recording started" : "Recording stopped",
          message: isRecording
            ? `${who} started screen recording.`
            : `${who} stopped screen recording.`,
          iconClass: isRecording ? "fa-solid fa-circle-dot" : "fa-solid fa-stop",
          closable: true,
        });
      }

      if (msg.action === "joinRequest") {
        // Show toast for host to approve/reject join request
        log("Received joinRequest:", msg.data);
        handleJoinRequest(msg.data || {});
      }

      if (msg.action === "forceLeave") {
        const reason = msg.data?.reason || "host-ended-meeting";
        const by = msg.data?.byName || "Host";
        log("forceLeave:", { reason, by });
        leaveAll({ skipApi: true, endedByHost: true });
      }
    };

    chatWs.onclose = () => log("WS chat disconnected");
    chatWs.onerror = (e) => log("WS chat error", e?.message || "");
  }

  function closeChatWs() {
    try { chatWs?.close(); } catch {}
    chatWs = null;
  }

  function sendChat(text) {
    const clean = String(text || "").trim();
    if (!clean) return;
    if (!chatWs || chatWs.readyState !== 1) return;
    chatWs.send(JSON.stringify({ action: "chat", data: { text: clean } }));
  }

  function sendRecordingStatus(isRecording) {
    if (!chatWs || chatWs.readyState !== 1) return;
    chatWs.send(JSON.stringify({ action: "recordingStatus", data: { isRecording: !!isRecording, byName: myName } }));
  }

  // ---------------- Join Request Handling ----------------
  async function handleJoinRequest({ requestId, name }) {
    if (!requestId || !name) return;

    log(`Join request from: ${name}`);

    showToast({
      title: "Join Request",
      message: `${name} wants to join the room`,
      iconClass: "fa-solid fa-right-to-bracket",
      actions: [
        {
          label: "Approve",
          className: "toast-btn-approve",
          onClick: async () => {
            await approveJoinRequest(requestId);
            log(`Approved ${name}`);
          },
        },
        {
          label: "Reject",
          className: "toast-btn-reject",
          onClick: async () => {
            await rejectJoinRequest(requestId);
            log(`Rejected ${name}`);
          },
        },
      ],
    });
  }

  async function approveJoinRequest(requestId) {
    try {
      await post(`/api/meetings/${encodeURIComponent(roomId)}/requests/${encodeURIComponent(requestId)}/approve`, {
        hostKey: hostKey,
      });
    } catch (e) {
      log("Approve error:", e?.message || e);
      throw e;
    }
  }

  async function rejectJoinRequest(requestId) {
    try {
      await post(`/api/meetings/${encodeURIComponent(roomId)}/requests/${encodeURIComponent(requestId)}/reject`, {
        hostKey: hostKey,
      });
    } catch (e) {
      log("Reject error:", e?.message || e);
      throw e;
    }
  }

  // ---------------- Chime core ----------------
  let meetingSession = null;
  let audioVideo = null;
  let currentAttendeeId = null;
  let isScreenSharing = false;
  let isRecording = false;
  let recRecorder = null;
  let recChunks = [];
  let recStream = null;
  let recStartTs = null;

  // We want mediasoup-like tile UX:
  // tiles: Map(tileKey -> tileState + DOM nodes)
  // tileKey is stable for our UI ("local" or `remote-${tileId}`)
  const tiles = new Map();
  const tileIdToKey = new Map();
  const attendeeToKey = new Map();
  const attendeePresence = new Map();

  // pinned: which tileKey is on stage
  let pinned = "local";

  function toDisplayName(raw) {
    const value = String(raw || "").trim();
    if (!value) return "";
    return value.replace(/-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i, "");
  }

  function clearTilesDom() {
    tilesEl.innerHTML = "";
    tiles.clear();
    tileIdToKey.clear();
    attendeeToKey.clear();
    attendeePresence.clear();
    setCount(0);
  }

  function setShareButtonState(on) {
    isScreenSharing = !!on;
    if (btnShareToggle) {
      btnShareToggle.dataset.on = on ? "true" : "false";
      setControlIcon(btnShareToggle, on ? "fa-solid fa-ban" : "fa-solid fa-display");
      btnShareToggle.title = on ? "Stop Share" : "Share Screen";
    }
  }

  function setRecordingButtonState(on) {
    isRecording = !!on;
    if (btnRecToggle) {
      btnRecToggle.dataset.on = on ? "true" : "false";
      setControlIcon(btnRecToggle, on ? "fa-solid fa-stop" : "fa-solid fa-circle-dot");
      btnRecToggle.title = on ? "Stop Recording" : "Start Recording";
    }
  }

  function pickSupportedMimeType() {
    const candidates = [
      "video/webm;codecs=vp9,opus",
      "video/webm;codecs=vp8,opus",
      "video/webm;codecs=opus",
      "video/webm",
    ];
    return candidates.find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function buildRecordingFilename(ts) {
    const dt = new Date(ts || Date.now());
    const safeRoomId = String(roomId || "ROOM").trim().toUpperCase().replace(/[^A-Z0-9-]/g, "-") || "ROOM";
    const safeTs = dt.toISOString().replace(/[:.]/g, "-");
    return `${safeRoomId}-${safeTs}.webm`;
  }

  async function startScreenShare() {
    if (!audioVideo) return;
    try {
      await audioVideo.startContentShareFromScreenCapture();
      setShareButtonState(true);
      log("Screen share started");
    } catch (e) {
      setShareButtonState(false);
      log("Screen share failed:", e?.message || e);
    }
  }

  function stopScreenShare() {
    if (!audioVideo) return;
    try {
      audioVideo.stopContentShare();
    } catch (e) {
      log("Stop screen share failed:", e?.message || e);
    }
    setShareButtonState(false);
    log("Screen share stopped");
  }

  async function startScreenRecording() {
    if (recRecorder) return;
    try {
      recStream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 30 },
        audio: true,
      });

      const mimeType = pickSupportedMimeType();
      recChunks = [];
      recStartTs = Date.now();
      recRecorder = new MediaRecorder(recStream, mimeType ? { mimeType } : undefined);

      recRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) recChunks.push(e.data);
      };

      recRecorder.onerror = (e) => {
        log("Recording error:", e?.error?.message || e);
      };

      recRecorder.onstop = () => {
        (async () => {
          try {
          const usedType = recRecorder?.mimeType || "video/webm";
          const blob = new Blob(recChunks, { type: usedType });
          const name = buildRecordingFilename(recStartTs || Date.now());

            const uploadResult = await uploadRecordingMultipart(blob, name, roomId);
            log("Recording uploaded:", uploadResult?.key || name);
            if (uploadResult?.location) {
              log("Recording URL:", uploadResult.location);
            }
          } catch (e) {
            const name = buildRecordingFilename(recStartTs || Date.now());
            const usedType = recRecorder?.mimeType || "video/webm";
            const blob = new Blob(recChunks, { type: usedType });
            log("Multipart upload failed, falling back to local download:", e?.message || e);
            downloadBlob(blob, name);
            log("Recording saved locally:", name);
          } finally {
          recChunks = [];
          recRecorder = null;
          if (recStream) {
            recStream.getTracks().forEach((t) => t.stop());
            recStream = null;
          }
          setRecordingButtonState(false);
          sendRecordingStatus(false);
          }
        })();
      };

      const vTrack = recStream.getVideoTracks()[0];
      if (vTrack) vTrack.onended = () => stopScreenRecording();

      recRecorder.start(500);
      setRecordingButtonState(true);
      sendRecordingStatus(true);
      log("Screen recording started");
    } catch (e) {
      log("Screen recording failed:", e?.message || e);
      if (recStream) {
        recStream.getTracks().forEach((t) => t.stop());
        recStream = null;
      }
      recRecorder = null;
      setRecordingButtonState(false);
      sendRecordingStatus(false);
    }
  }

  function stopScreenRecording() {
    if (!recRecorder) return;
    try {
      recRecorder.stop();
      log("Stopping recording...");
    } catch (e) {
      log("Stop recording failed:", e?.message || e);
      setRecordingButtonState(false);
      sendRecordingStatus(false);
    }
  }

  function hasAnotherTileIdForKey(tileKey, exceptTileId) {
    for (const [tid, key] of tileIdToKey.entries()) {
      if (tid !== exceptTileId && key === tileKey) return true;
    }
    return false;
  }

  function ensureTileDom(tileKey, { name, tag }) {
    // Create same style as mediasoup tiles (wrapper + meta + video)
    let t = tiles.get(tileKey);
    if (t?.el) return t;

    const wrap = document.createElement("div");
    wrap.className = "tile";
    wrap.dataset.tileKey = tileKey;

    const meta = document.createElement("div");
    meta.className = "tile-meta";
    meta.innerHTML = `
      <span class="tag tileName">${escapeHtml(name || "-")}</span>
      <span class="tag tileTag">${escapeHtml(tag || "-")}</span>
    `;

    const v = document.createElement("video");
    v.autoplay = true;
    v.playsInline = true;
    v.muted = true;

    // click-to-stage pin (mediasoup parity)
    wrap.onclick = () => pinToStage(tileKey);

    wrap.appendChild(meta);
    wrap.appendChild(v);
    tilesEl.appendChild(wrap);

    t = { tileKey, el: wrap, videoEl: v, name, tag, chimeTileId: null, local: false, attendeeId: null };
    tiles.set(tileKey, t);
    setCount(tiles.size);
    return t;
  }

  function updateTileMeta(tileKey, { name, tag }) {
    const t = tiles.get(tileKey);
    if (!t?.el) return;
    const nameEl = t.el.querySelector(".tileName");
    const tagEl = t.el.querySelector(".tileTag");
    if (nameEl) nameEl.textContent = name || "-";
    if (tagEl) tagEl.textContent = tag || "-";
    t.name = name;
    t.tag = tag;
  }

  function removeTile(tileKey) {
    const t = tiles.get(tileKey);
    if (!t) return;
    try { t.videoEl.srcObject = null; } catch {}
    if (t.el?.parentElement) t.el.parentElement.removeChild(t.el);
    tiles.delete(tileKey);
    setCount(tiles.size);

    if (pinned === tileKey) {
      pinned = "local";
      // If local exists, rebind it to stage will happen on next local update
      setStageMeta({ name: myName || "You", tag: "camera" });
    }
  }

  function pinToStage(tileKey) {
    const t = tiles.get(tileKey);
    if (!t) return;

    pinned = tileKey;
    setStageMeta({ name: t.name || "-", tag: t.tag || "-" });

    // Keep tile bound in grid and mirror its stream to stage.
    if (t.local) {
      if (t.videoEl?.srcObject) {
        stageVideo.srcObject = t.videoEl.srcObject;
      } else if (t.chimeTileId != null) {
        audioVideo.bindVideoElement(t.chimeTileId, t.videoEl);
        stageVideo.srcObject = t.videoEl.srcObject || null;
      }
      stageVideo.muted = true;
    } else {
      if (t.chimeTileId != null) audioVideo.bindVideoElement(t.chimeTileId, t.videoEl);
      stageVideo.srcObject = t.videoEl?.srcObject || null;
      stageVideo.muted = true;

      if (!stageVideo.srcObject && t.videoEl) {
        t.videoEl.onloadedmetadata = () => {
          if (pinned === tileKey) {
            stageVideo.srcObject = t.videoEl.srcObject || null;
            stageVideo.muted = true;
          }
        };
      }
    }

    stageVideo.playsInline = true;
    stageVideo.autoplay = true;
  }

  function fallbackStageToRemoteIfLocalUnavailable() {
    if (pinned !== "local") return;

    const localTile = tiles.get("local");
    const localHasStream = !!(localTile?.videoEl?.srcObject || localTile?.chimeTileId != null);
    if (localHasStream) return;

    for (const [tileKey] of tiles.entries()) {
      if (tileKey !== "local") {
        pinToStage(tileKey);
        return;
      }
    }
  }

  async function joinChimeFlow({ isHost }) {
    // Your backend routes: host creates + joins; guest requests + polls approval.
    // This expects your server routes to return { Meeting, Attendee, ... }.
    // If your exact response shape differs, adjust only here.

    if (isHost) {
      const existingHostKey = (hostKey || sessionStorage.getItem("hostKey") || "").trim();
      const existingRoomId = (roomId || getRoomFromUrl() || "").trim().toUpperCase();

      if (existingHostKey && existingRoomId) {
        roomId = existingRoomId;
        hostKey = existingHostKey;

        const joined = await post(`/api/meetings/${encodeURIComponent(roomId)}/host-join`, {
          hostName: myName,
          hostKey: hostKey,
        });

        return joined;
      }

      const created = await post(`/api/meetings/create-room`, { hostName: myName });
      // make UI show room code in lobby input for copy
      roomId = String(created.roomId || "").toUpperCase();
      hostKey = created.hostKey; // Store for approve/reject operations
      if (lobbyInput) lobbyInput.value = roomId;

      const joined = await post(`/api/meetings/${encodeURIComponent(roomId)}/host-join`, {
        hostName: myName,
        hostKey: created.hostKey,
      });

      return joined; // must contain Meeting + Attendee
    }

    // guest
    const rid = roomId;
    const req = await post(`/api/meetings/${encodeURIComponent(rid)}/requests`, { name: myName });

    for (;;) {
      const r = await fetch(`${API_BASE}/api/meetings/${encodeURIComponent(rid)}/requests/${encodeURIComponent(req.requestId)}`);
      const st = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(st?.error || r.statusText);

      if (st.status === "approved") return st;      // contains Meeting + Attendee
      if (st.status === "rejected") throw new Error("Host rejected your request");
      await new Promise((res) => setTimeout(res, 1200));
    }
  }

  async function startChime(Meeting, Attendee) {
    currentAttendeeId = Attendee?.AttendeeId || null;

    const logger = new ConsoleLogger("Chime", LogLevel.INFO);
    const deviceController = new DefaultDeviceController(logger);
    const cfg = new MeetingSessionConfiguration({ Meeting }, { Attendee });

    meetingSession = new DefaultMeetingSession(cfg, logger, deviceController);
    audioVideo = meetingSession.audioVideo;

    // Observer to mirror mediasoup "newProducer/producerClosed" behavior
    audioVideo.addObserver({
      videoTileDidUpdate: (ts) => {
        if (!ts.tileId) return;

        const isLocal = !!ts.localTile;
        const identity = ts.boundAttendeeId || ts.boundExternalUserId || `tile-${ts.tileId}`;

        let tileKey = "local";
        if (!isLocal) {
          tileKey = attendeeToKey.get(identity) || tileIdToKey.get(ts.tileId) || `remote-${identity}`;
          attendeeToKey.set(identity, tileKey);

          const prevKeyForTileId = tileIdToKey.get(ts.tileId);
          if (prevKeyForTileId && prevKeyForTileId !== tileKey && !hasAnotherTileIdForKey(prevKeyForTileId, ts.tileId)) {
            removeTile(prevKeyForTileId);
          }
          tileIdToKey.set(ts.tileId, tileKey);
        }

        const name = isLocal
          ? (myName || "You")
          : (toDisplayName(ts.boundExternalUserId) || toDisplayName(ts.boundAttendeeId) || "Peer");
        const tag = ts.isContent ? "screen" : "camera";

        if (isLocal) {
          for (const [existingTileId, existingKey] of tileIdToKey.entries()) {
            if (existingKey === "local" && existingTileId !== ts.tileId) {
              tileIdToKey.delete(existingTileId);
            }
          }
          tileIdToKey.set(ts.tileId, "local");

          const t = ensureTileDom("local", { name, tag });
          t.chimeTileId = ts.tileId;
          t.local = true;
          updateTileMeta("local", { name, tag });
          audioVideo.bindVideoElement(ts.tileId, t.videoEl);
          t.videoEl.muted = true;

          // Stage defaults to local until user pins another tile
          if (pinned === "local") {
            stageVideo.srcObject = t.videoEl.srcObject || null;
            stageVideo.muted = true;
            setStageMeta({ name, tag });

            if (!stageVideo.srcObject) {
              t.videoEl.onloadedmetadata = () => {
                if (pinned === "local") {
                  stageVideo.srcObject = t.videoEl.srcObject || null;
                  stageVideo.muted = true;
                }
              };
            }
          }
          return;
        }

        // Remote tiles in grid
        const t = ensureTileDom(tileKey, { name, tag });
        t.chimeTileId = ts.tileId;
        t.local = false;
        t.attendeeId = ts.boundAttendeeId || t.attendeeId || null;
        updateTileMeta(tileKey, { name, tag });

        audioVideo.bindVideoElement(ts.tileId, t.videoEl);
        if (pinned === tileKey) {
          stageVideo.srcObject = t.videoEl.srcObject || null;
          stageVideo.muted = true;

          if (!stageVideo.srcObject) {
            t.videoEl.onloadedmetadata = () => {
              if (pinned === tileKey) {
                stageVideo.srcObject = t.videoEl.srcObject || null;
                stageVideo.muted = true;
              }
            };
          }
        }

        fallbackStageToRemoteIfLocalUnavailable();
      },

      videoTileWasRemoved: (tileId) => {
        const tileKey = tileIdToKey.get(tileId);
        tileIdToKey.delete(tileId);

        if (tileKey === "local") {
          const localTile = tiles.get("local");
          if (localTile) {
            localTile.chimeTileId = null;
            try { localTile.videoEl.srcObject = null; } catch {}
          }
          if (pinned === "local") {
            try { stageVideo.srcObject = null; } catch {}
            setStageMeta({ name: myName || "You", tag: "camera" });
            fallbackStageToRemoteIfLocalUnavailable();
          }
          return;
        }

        if (tileKey && tileKey !== "local" && !hasAnotherTileIdForKey(tileKey, tileId)) {
          const t = tiles.get(tileKey);
          const mappedAttendeeId = t?.attendeeId || [...attendeeToKey.entries()].find(([, key]) => key === tileKey)?.[0] || null;
          const stillPresent = !!(mappedAttendeeId && attendeePresence.get(mappedAttendeeId)?.present);
          const isContentTile = !!(mappedAttendeeId && String(mappedAttendeeId).endsWith("#content")) || t?.tag === "screen";

          if (stillPresent && !isContentTile) {
            if (t) {
              t.chimeTileId = null;
              try { t.videoEl.srcObject = null; } catch {}
              const fallbackName = t.name || toDisplayName(attendeePresence.get(mappedAttendeeId)?.name) || "Participant";
              updateTileMeta(tileKey, { name: fallbackName, tag: "camera off" });
            }
          } else {
            removeTile(tileKey);

            for (const [attendeeId, key] of attendeeToKey.entries()) {
              if (key === tileKey) attendeeToKey.delete(attendeeId);
            }
          }

          fallbackStageToRemoteIfLocalUnavailable();
        }
      },
      contentShareDidStart: () => {
        setShareButtonState(true);
      },
      contentShareDidStop: () => {
        setShareButtonState(false);
      },
    });

    audioVideo.start();

    // Ensure local participant tile exists even before first local video frame
    const localPlaceholder = ensureTileDom("local", { name: myName || "You", tag: "joined" });
    localPlaceholder.local = true;

    audioVideo.realtimeSubscribeToAttendeeIdPresence((attendeeId, present, externalUserId) => {
      if (!attendeeId || attendeeId.endsWith("#content")) return;

      attendeePresence.set(attendeeId, {
        present: !!present,
        name: externalUserId || attendeePresence.get(attendeeId)?.name || null,
      });

      const isSelf = attendeeId === currentAttendeeId;
      const prettyName = isSelf
        ? (myName || "You")
        : (toDisplayName(externalUserId) || toDisplayName(attendeeId) || "Participant");

      if (present) {
        if (isSelf) {
          const t = ensureTileDom("local", { name: prettyName, tag: "joined" });
          t.local = true;
          updateTileMeta("local", { name: prettyName, tag: t.chimeTileId != null ? "camera" : "joined" });
          return;
        }

        const tileKey = attendeeToKey.get(attendeeId) || `remote-${attendeeId}`;
        attendeeToKey.set(attendeeId, tileKey);
        const t = ensureTileDom(tileKey, { name: prettyName, tag: "joined" });
        t.local = false;
        t.attendeeId = attendeeId;
        updateTileMeta(tileKey, { name: prettyName, tag: t.chimeTileId != null ? "camera" : "joined" });
        return;
      }

      if (isSelf) return;

      const tileKey = attendeeToKey.get(attendeeId);
      attendeeToKey.delete(attendeeId);
      if (!tileKey) return;
      if (!hasAnotherTileIdForKey(tileKey, null)) {
        removeTile(tileKey);
      }
    });

    const preJoinCameraOn = (sessionStorage.getItem("preJoinCameraOn") || "true").trim().toLowerCase() !== "false";
    const preJoinCameraDeviceId = (sessionStorage.getItem("preJoinCameraDeviceId") || "").trim();

    // Choose devices
    const auds = await audioVideo.listAudioInputDevices();
    const vids = await audioVideo.listVideoInputDevices();
    if (auds[0]) await audioVideo.startAudioInput(auds[0].deviceId);

    if (preJoinCameraOn && vids.length > 0) {
      const preferred = vids.find((d) => d.deviceId === preJoinCameraDeviceId) || vids[0];
      await audioVideo.startVideoInput(preferred.deviceId);
      audioVideo.startLocalVideoTile();
    } else {
      try { await audioVideo.stopVideoInput(); } catch {}
      try { audioVideo.stopLocalVideoTile(); } catch {}
    }

    // Initialize button states
    if (btnCam) {
      btnCam.dataset.on = preJoinCameraOn ? "true" : "false";
      setControlIcon(btnCam, preJoinCameraOn ? "fa-solid fa-video" : "fa-solid fa-video-slash");
    }

    setShareButtonState(false);
    setRecordingButtonState(false);

    setInfo("connected (chime)");
    log("Chime joined ✅");
  }

  function isCurrentUserHost() {
    return !!hostKey || (sessionStorage.getItem("joinMode") || "").trim() === "host";
  }

  function promptHostLeaveOptions() {
    showToast({
      title: "Leave meeting",
      message: "Choose: leave only for yourself, or end meeting for all members.",
      icon: "🚪",
      actions: [
        {
          label: "Leave alone",
          className: "toast-btn-reject",
          onClick: async () => {
            await leaveAll({ leaveScope: "self" });
          },
        },
        {
          label: "Leave all members",
          className: "toast-btn-approve",
          onClick: async () => {
            await leaveAll({ leaveScope: "all" });
          },
        },
      ],
    });
  }

  async function leaveAll({ leaveScope = "self", skipApi = false, endedByHost = false } = {}) {
    if (isLeaving) return;
    isLeaving = true;

    const leaveRoomId = roomId;
    const leaveAttendeeId = currentAttendeeId;

    console.log(encodeURIComponent(leaveRoomId))

    if (!skipApi && leaveRoomId) {
      const leaveEndpoint = `/api/meetings/${encodeURIComponent(leaveRoomId)}/leave`;
      try {
        await post(leaveEndpoint, {
          attendeeId: leaveAttendeeId,
          leaveScope,
          hostKey: leaveScope === "all" ? hostKey : undefined,
          byName: myName || null,
        });
      } catch (e) {
        log("leave API failed:", {
          endpoint: leaveEndpoint,
          roomId: leaveRoomId,
          attendeeId: leaveAttendeeId,
          leaveScope,
          message: e?.message || String(e),
        });
      }
    }

    try { stopScreenRecording(); } catch {}
    try { stopScreenShare(); } catch {}

    try { audioVideo?.stopLocalVideoTile(); } catch {}
    try { audioVideo?.stopContentShare(); } catch {}
    try { await audioVideo?.stopVideoInput(); } catch {}
    try { await audioVideo?.stopAudioInput(); } catch {}
    try { audioVideo?.stop(); } catch {}
    meetingSession = null;
    audioVideo = null;

    clearTilesDom();
    closeChatWs();

    // Reset variables
    hostKey = null;
    roomId = null;
    currentAttendeeId = null;

    try {
      sessionStorage.removeItem("joinMode");
      sessionStorage.removeItem("hostKey");
    } catch {}

    // Remove room from URL so user is not still in meeting context
    try {
      const u = new URL(location.href);
      u.searchParams.delete("room");
      history.replaceState({}, "", u.toString());
    } catch {}

    // Reset button states
    if (btnCam) {
      btnCam.dataset.on = "false";
      setControlIcon(btnCam, "fa-solid fa-video");
    }
    setShareButtonState(false);
    setRecordingButtonState(false);

    setInfo("disconnected");
    setStageMeta({ name: "-", tag: "-" });
    pinned = "local";
    if (stageVideo) {
      try { stageVideo.srcObject = null; } catch {}
    }

    if (endedByHost) {
      alert("Host ended the meeting. You have been disconnected.");
    }

    location.href = "/lobby.html";
    log("Left");
  }

  // ---------------- UI wiring (same buttons) ----------------
  // Info overlay state
  let isInfoOpen = false;

  function setInfoOpen(on) {
    isInfoOpen = !!on;
    if (infoOverlay) infoOverlay.style.display = isInfoOpen ? "block" : "none";
  }

  function renderInfoOverlay() {
    if (!infoBody || !isInfoOpen) return;
    const avsState = audioVideo ? "connected" : "disconnected";
    const joinMode = (sessionStorage.getItem("joinMode") || "-").trim() || "-";
    const wsState = chatWs
      ? ({ 0: "CONNECTING", 1: "OPEN", 2: "CLOSING", 3: "CLOSED" }[chatWs.readyState] || String(chatWs.readyState))
      : "none";

    const roomTiles = [];
    for (const [k, t] of tiles.entries()) {
      roomTiles.push(`${k}${t?.chimeTileId != null ? `(#${t.chimeTileId})` : ""}`);
    }

    const audioTracks = stageVideo?.srcObject?.getAudioTracks?.() || [];
    const videoTracks = stageVideo?.srcObject?.getVideoTracks?.() || [];
    const localVideoTrack = videoTracks[0] || null;
    const localAudioTrack = audioTracks[0] || null;

    const vSettings = localVideoTrack?.getSettings?.() || {};
    const aSettings = localAudioTrack?.getSettings?.() || {};

    const rows = [
      ["SESSION", ""],
      ["engine", "chime"],
      ["status", avsState],
      ["room", roomId || "-"],
      ["name", myName || "-"],
      ["role", isCurrentUserHost() ? "host" : "participant"],
      ["joinMode", joinMode],
      ["attendeeId", currentAttendeeId || "-"],
      ["hostKey", hostKey ? "present" : "none"],

      ["SIGNALING", ""],
      ["chat ws", wsState],
      ["chat open", chatWs?.readyState === 1 ? "yes" : "no"],
      ["isLeaving", isLeaving ? "true" : "false"],

      ["MEDIA", ""],
      ["mic muted", audioVideo ? (audioVideo.realtimeIsLocalAudioMuted() ? "yes" : "no") : "-"],
      ["camera state", btnCam?.dataset?.on === "false" ? "off" : "on"],
      ["screen share", isScreenSharing ? "on" : "off"],
      ["recording", isRecording ? "on" : "off"],
      ["recorder", recRecorder ? recRecorder.state : "none"],
      ["record chunks", String(recChunks?.length || 0)],
      ["record stream", recStream ? "active" : "none"],

      ["TILES", ""],
      ["tiles total", String(tiles.size)],
      ["tileId map", String(tileIdToKey.size)],
      ["attendee map", String(attendeeToKey.size)],
      ["pinned", pinned || "-"],
      ["tile keys", roomTiles.join(", ") || "none"],

      ["STAGE TRACK", ""],
      ["video track", localVideoTrack ? `${localVideoTrack.readyState}/${localVideoTrack.enabled ? "on" : "off"}` : "none"],
      ["resolution", vSettings.width && vSettings.height ? `${vSettings.width}x${vSettings.height}` : "-"],
      ["frameRate", vSettings.frameRate ? `${Math.round(vSettings.frameRate)}fps` : "-"],
      ["audio track", localAudioTrack ? `${localAudioTrack.readyState}/${localAudioTrack.enabled ? "on" : "off"}` : "none"],
      ["sampleRate", aSettings.sampleRate ? `${aSettings.sampleRate}Hz` : "-"],
    ];

    infoBody.innerHTML = rows
      .map(([k, val]) => {
        if (val === "") {
          return `<div class="info-section">${k}</div>`;
        }
        return `
          <div class="info-row">
            <div class="info-key">${k}</div>
            <div class="info-val"><span class="info-pill">${String(val)}</span></div>
          </div>
        `;
      })
      .join("");
  }

  btnToggleChat && (btnToggleChat.onclick = () => {
    if (!chatPanel) return;
    chatPanel.classList.toggle("open");
  });

  chatSend && (chatSend.onclick = () => sendChat(chatInput?.value || ""));
  chatInput && (chatInput.onkeydown = (e) => {
    if (e.key === "Enter") sendChat(chatInput.value || "");
  });

  btnInvite && (btnInvite.onclick = async () => {
    const rid = roomId || getRoomFromUrl();
    if (!rid) return;
    const url = `${location.origin}/?room=${encodeURIComponent(rid)}`;
    try {
      await navigator.clipboard.writeText(url);
      log("Invite copied:", url);
    } catch {
      log("Invite:", url);
    }
  });

  btnJoin && (btnJoin.onclick = () => {
    location.href = "/lobby.html";
  });

  btnLeave && (btnLeave.onclick = () => {
    if (isCurrentUserHost()) {
      promptHostLeaveOptions();
      return;
    }
    leaveAll({ leaveScope: "self" });
  });

  btnMute && (btnMute.onclick = () => {
    if (!audioVideo) return;
    const muted = audioVideo.realtimeIsLocalAudioMuted();
    audioVideo.realtimeMuteLocalAudio(!muted);
    log(muted ? "Mic unmuted" : "Mic muted");
  });

  btnCam && (btnCam.onclick = async () => {
    if (!audioVideo) return;
    // Use a simple boolean stored on DOM dataset:
    const on = btnCam.dataset.on !== "false";
    if (on) {
      // Turn off camera: stop video input and local tile
      audioVideo.stopLocalVideoTile();
      await audioVideo.stopVideoInput();
      btnCam.dataset.on = "false";
      setControlIcon(btnCam, "fa-solid fa-video-slash");
      log("Camera off");
    } else {
      // Turn on camera: restart video input and local tile
      const vids = await audioVideo.listVideoInputDevices();
      if (vids[0]) {
        await audioVideo.startVideoInput(vids[0].deviceId);
        audioVideo.startLocalVideoTile();
        btnCam.dataset.on = "true";
        setControlIcon(btnCam, "fa-solid fa-video");
        log("Camera on");
      } else {
        log("No camera found");
      }
    }
  });

  btnFlipCam && (btnFlipCam.onclick = async () => {
    if (!audioVideo) return;
    // Get available video devices and switch to next one
    const devices = await audioVideo.listVideoInputDevices();
    if (devices.length < 2) {
      log("Only one camera available");
      return;
    }
    const currentDevice = audioVideo.getActiveVideoInputDevice?.();
    const currentIdx = devices.findIndex(d => d.deviceId === currentDevice?.deviceId);
    const nextIdx = (currentIdx + 1) % devices.length;
    await audioVideo.startVideoInput(devices[nextIdx].deviceId);
    try { audioVideo.stopLocalVideoTile(); } catch {}
    audioVideo.startLocalVideoTile();
    log("Camera flipped");
  });

  btnShareToggle && (btnShareToggle.onclick = async () => {
    if (!audioVideo) return;
    if (isScreenSharing) {
      stopScreenShare();
      return;
    }
    await startScreenShare();
  });

  btnRecToggle && (btnRecToggle.onclick = () => {
    if (isRecording) {
      stopScreenRecording();
      return;
    }
    startScreenRecording();
  });

  btnInfo && (btnInfo.onclick = () => {
    setInfoOpen(!isInfoOpen);
    renderInfoOverlay();
  });

  btnInfoClose && (btnInfoClose.onclick = () => setInfoOpen(false));

  // Update info overlay periodically
  setInterval(() => {
    renderInfoOverlay();
  }, 1000);

  // ---------------- Lobby wiring ----------------
  lobbyCreate && (lobbyCreate.onclick = async () => {
    try {
      if (lobbyError) {
        lobbyError.textContent = "";
        lobbyError.style.display = "none";
      }
      myName = (lobbyName?.value || "").trim();
      if (!myName) throw new Error("Enter your name");

      // Disable button during operation
      lobbyCreate.disabled = true;
      setInfo("connecting...");
      // Create + host join
      const joined = await joinChimeFlow({ isHost: true });

      // Make room in URL too (like mediasoup)
      const rid = roomId;
      const u = new URL(location.href);
      u.searchParams.set("room", rid);
      history.replaceState({}, "", u.toString());

      // Start WS chat parity
      openChatWs();

      // Hide lobby
      lobby.style.display = "none";

      await startChime(joined.Meeting || joined.meeting || joined.MeetingInfo, joined.Attendee || joined.attendee);

      // Show success toast to confirm the toast system works
      showToast({
        title: "Room Created",
        message: `Room ${rid} created successfully. You can now approve join requests.`,
        iconClass: "fa-solid fa-circle-check",
        duration: 5000,
      });

    } catch (e) {
      setInfo("disconnected");
      if (lobbyError) {
        lobbyError.textContent = e?.message || String(e);
        lobbyError.style.display = "block";
      }
      log("create error:", e?.message || e);
    } finally {
      if (lobbyCreate) lobbyCreate.disabled = false;
    }
  });

  lobbyJoin && (lobbyJoin.onclick = async () => {
    try {
      if (lobbyError) {
        lobbyError.textContent = "";
        lobbyError.style.display = "none";
      }
      myName = (lobbyName?.value || "").trim();
      roomId = (lobbyInput?.value || getRoomFromUrl() || "").trim().toUpperCase();

      if (!myName) throw new Error("Enter your name");
      if (!roomId) throw new Error("Enter room code");

      // Disable button during operation
      lobbyJoin.disabled = true;
      setInfo("waiting for host approval...");
      const approved = await joinChimeFlow({ isHost: false });

      // Update URL with room parameter (like mediasoup)
      const u = new URL(location.href);
      u.searchParams.set("room", roomId);
      history.replaceState({}, "", u.toString());

      // Start WS chat parity
      openChatWs();

      lobby.style.display = "none";
      setInfo("connecting...");

      await startChime(approved.Meeting || approved.meeting || approved.MeetingInfo, approved.Attendee || approved.attendee);

    } catch (e) {
      setInfo("disconnected");
      if (lobbyError) {
        lobbyError.textContent = e?.message || String(e);
        lobbyError.style.display = "block";
      }
      log("join error:", e?.message || e);
    } finally {
      if (lobbyJoin) lobbyJoin.disabled = false;
    }
  });

  // Initialize defaults
  roomId = getRoomFromUrl();
  setInfo("disconnected");
  setStageMeta({ name: "-", tag: "-" });
  setCount(0);

  if (!roomId) {
    location.href = "/lobby.html";
    return;
  }

  myName = (sessionStorage.getItem("displayName") || "").trim();
  const joinMode = (sessionStorage.getItem("joinMode") || "").trim();
  if (joinMode === "host") {
    hostKey = (sessionStorage.getItem("hostKey") || "").trim() || null;
  }

  if (!myName || (joinMode !== "host" && joinMode !== "guest")) {
    location.href = "/lobby.html";
    return;
  }

  ;(async () => {
    try {
      setInfo(joinMode === "guest" ? "waiting for host approval..." : "connecting...");
      const joined = await joinChimeFlow({ isHost: joinMode === "host" });
      openChatWs();
      setInfo("connecting...");
      await startChime(joined.Meeting || joined.meeting || joined.MeetingInfo, joined.Attendee || joined.attendee);
    } catch (e) {
      log("Auto-join error:", e?.message || e);
      location.href = "/lobby.html";
    }
  })();
  
  // Expose debug functions for testing
  window.chimeDebug = {
    testToast: () => {
      showToast({
        title: "Test Toast",
        message: "This is a test notification",
        iconClass: "fa-solid fa-flask",
        duration: 5000,
      });
      log("Test toast shown");
    },
    testJoinRequest: () => {
      handleJoinRequest({ requestId: "test-123", name: "Test User" });
      log("Test join request shown");
    },
    showToast,
    log,
  };
  
  log("Chime client ready (parity mode)");
  log("Test toast with: window.chimeDebug.testToast()");
}
