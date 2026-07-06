const createBtn = document.getElementById("lobbyCreate");
const joinBtn = document.getElementById("lobbyJoin");
const nameInput = document.getElementById("lobbyName");
const roomInput = document.getElementById("lobbyInput");
const errorEl = document.getElementById("lobbyError");
const previewEl = document.getElementById("lobbyPreview");
const camToggleBtn = document.getElementById("lobbyCamToggle");

const engine = (window.APP_CONFIG?.ENGINE || "mediasoup").toLowerCase();
const PREJOIN_CAMERA_ON_KEY = "preJoinCameraOn";
const PREJOIN_CAMERA_DEVICE_KEY = "preJoinCameraDeviceId";

let previewStream = null;
let previewTrack = null;
let isCameraOn = true;

function showError(msg) {
  if (!errorEl) return;
  errorEl.textContent = msg;
  errorEl.style.display = "block";
}

function clearError() {
  if (!errorEl) return;
  errorEl.textContent = "";
  errorEl.style.display = "none";
}

function getName() {
  return (nameInput?.value || "").trim();
}

function getRoom() {
  return (roomInput?.value || "").trim().toUpperCase();
}

function persistCameraPref() {
  try {
    sessionStorage.setItem(PREJOIN_CAMERA_ON_KEY, isCameraOn ? "true" : "false");
    if (previewTrack?.getSettings?.().deviceId) {
      sessionStorage.setItem(PREJOIN_CAMERA_DEVICE_KEY, previewTrack.getSettings().deviceId);
    }
  } catch {}
}

function getSavedCameraDeviceId() {
  return (sessionStorage.getItem(PREJOIN_CAMERA_DEVICE_KEY) || "").trim();
}

function setCamToggleLabel() {
  if (!camToggleBtn) return;
  camToggleBtn.textContent = isCameraOn ? "Turn camera off" : "Turn camera on";
}

function stopPreview() {
  if (previewStream) {
    previewStream.getTracks().forEach((t) => t.stop());
  }
  previewStream = null;
  previewTrack = null;
  if (previewEl) previewEl.srcObject = null;
}

async function startPreview() {
  stopPreview();
  const savedDeviceId = getSavedCameraDeviceId();
  const videoConstraints = savedDeviceId
    ? { deviceId: { exact: savedDeviceId } }
    : { facingMode: "user" };

  previewStream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints, audio: false });
  previewTrack = previewStream.getVideoTracks()[0] || null;
  if (previewEl) {
    previewEl.srcObject = previewStream;
    try { await previewEl.play(); } catch {}
  }
}

async function setCameraOn(on) {
  isCameraOn = !!on;

  if (isCameraOn) {
    try {
      await startPreview();
      clearError();
    } catch (e) {
      isCameraOn = false;
      stopPreview();
      showError("Camera preview unavailable. You can still join without camera.");
    }
  } else {
    stopPreview();
    clearError();
  }

  setCamToggleLabel();
  persistCameraPref();
}

function goToMeeting(roomId) {
  const url = new URL(`${location.origin}/`);
  url.searchParams.set("room", roomId);
  location.href = url.toString();
}

async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.error || res.statusText || "Request failed");
  return data;
}

async function onCreate() {
  clearError();
  const name = getName();
  if (!name) return showError("Enter your name");

  sessionStorage.setItem("displayName", name);
  persistCameraPref();

  createBtn.disabled = true;
  try {
    if (engine === "chime") {
      const data = await apiPost("/api/meetings/create-room", { hostName: name });
      if (!data?.roomId || !data?.hostKey) throw new Error("Invalid create-room response");

      sessionStorage.setItem("joinMode", "host");
      sessionStorage.setItem("hostKey", data.hostKey);
      goToMeeting(String(data.roomId).toUpperCase());
      return;
    }

    sessionStorage.removeItem("joinMode");
    sessionStorage.removeItem("hostKey");
    const data = await apiPost("/api/rooms", {});
    if (!data?.roomId) throw new Error("Invalid room response");
    goToMeeting(String(data.roomId).toUpperCase());
  } catch (e) {
    showError(e?.message || String(e));
  } finally {
    createBtn.disabled = false;
  }
}

function isRoomFormatValid(roomId) {
  return /^(?:[A-Z]{3}-\d{3}|[A-Z]{3}-\d{3}-[A-Z]{3})$/.test(roomId);
}

async function onJoin() {
  clearError();
  const name = getName();
  const room = getRoom();

  if (!name) return showError("Enter your name");
  if (!room) return showError("Enter room id");
  if (!isRoomFormatValid(room)) return showError("Room format must be ABC-123 or ABC-123-XYZ");

  sessionStorage.setItem("displayName", name);
  persistCameraPref();

  if (engine === "chime") {
    sessionStorage.setItem("joinMode", "guest");
    sessionStorage.removeItem("hostKey");
  } else {
    sessionStorage.removeItem("joinMode");
    sessionStorage.removeItem("hostKey");
  }

  goToMeeting(room);
}

createBtn?.addEventListener("click", onCreate);
joinBtn?.addEventListener("click", onJoin);
camToggleBtn?.addEventListener("click", async () => {
  await setCameraOn(!isCameraOn);
});
roomInput?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") onJoin();
});
nameInput?.addEventListener("keydown", (e) => {
  if (e.key === "Enter") onJoin();
});

const existingName = (sessionStorage.getItem("displayName") || "").trim();
if (existingName && nameInput) nameInput.value = existingName;

const rid = new URL(location.href).searchParams.get("room");
if (rid && roomInput) roomInput.value = String(rid).toUpperCase();

const savedCam = (sessionStorage.getItem(PREJOIN_CAMERA_ON_KEY) || "true").trim().toLowerCase();
isCameraOn = savedCam !== "false";
setCamToggleLabel();
setCameraOn(isCameraOn);

window.addEventListener("beforeunload", () => {
  stopPreview();
});
