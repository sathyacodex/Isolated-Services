// backend/store/lobbyStore.js
import crypto from "crypto";

// roomId -> { hostKey, meeting, requests: Map(requestId -> reqObj) }
const rooms = new Map();

function id(prefix = "req") {
  return `${prefix}_${crypto.randomBytes(8).toString("hex")}`;
}

export const lobbyStore = {
  ensureRoom(roomId) {
    if (!rooms.has(roomId)) {
      rooms.set(roomId, { hostKey: id("host"), meeting: null, requests: new Map() });
    }
    return rooms.get(roomId);
  },

  getRoom(roomId) {
    return rooms.get(roomId) || null;
  },

  setMeeting(roomId, meeting) {
    const room = lobbyStore.ensureRoom(roomId);
    room.meeting = meeting;
  },

  createRequest(roomId, name) {
    const room = lobbyStore.ensureRoom(roomId);
    const requestId = id("req");
    room.requests.set(requestId, { requestId, name, status: "pending", createdAt: Date.now() });
    return room.requests.get(requestId);
  },

  listPending(roomId) {
    const room = lobbyStore.getRoom(roomId);
    if (!room) return [];
    return [...room.requests.values()].filter((r) => r.status === "pending");
  },

  approve(roomId, requestId) {
    const room = lobbyStore.getRoom(roomId);
    if (!room) return null;
    const r = room.requests.get(requestId);
    if (!r) return null;
    r.status = "approved";
    r.approvedAt = Date.now();
    return r;
  },

  reject(roomId, requestId) {
    const room = lobbyStore.getRoom(roomId);
    if (!room) return null;
    const r = room.requests.get(requestId);
    if (!r) return null;
    r.status = "rejected";
    r.rejectedAt = Date.now();
    return r;
  },
};
