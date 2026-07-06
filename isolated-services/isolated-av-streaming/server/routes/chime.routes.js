import express from "express";
import { meetingStore } from "../store/meetingStore.js";
import { lobbyStore } from "../store/lobby-store.js";
import {
  createMeeting,
  createAttendee,
  listAttendees,
  deleteAttendee,
} from "../services/chime.service.js";
import { notifyHost, notifyRoom } from "../server.js";

const router = express.Router();

/** helper: enterprise-style room id ABC-123 */
function genRoomId() {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  const part1 = Array.from({ length: 3 }, () => letters[Math.floor(Math.random() * letters.length)]).join("");
  const part2 = String(Math.floor(100 + Math.random() * 900));
  const part3 = Array.from({ length: 3 }, () => letters[Math.floor(Math.random() * letters.length)]).join("");
  return `${part1}-${part2}-${part3}`;
}

/** helper: auth host */
function assertHost(roomId, hostKey) {
  const room = lobbyStore.getRoom(roomId);
  if (!room) return { ok: false, err: "Room not found" };
  if (!hostKey || hostKey !== room.hostKey) return { ok: false, err: "Invalid hostKey" };
  return { ok: true, room };
}

/**
 * Creates a new meeting room with unique room ID and host authentication key.
 * Returns roomId and hostKey for the host to manage the room.
 * 
 * POST /api/meetings/create-room
 * body: { hostName }  (optional for now)
 * -> { roomId, hostKey }
 * 
 * @openapi
 * /api/meetings/create-room:
 *   post:
 *     summary: Host creates a new room
 *     tags: [Meetings]
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             $ref: "#/components/schemas/CreateRoomRequest"
 *     responses:
 *       200:
 *         description: Room created
 *         content:
 *           application/json:
 *             schema:
 *               $ref: "#/components/schemas/CreateRoomResponse"
 *       400:
 *         description: Validation error
 *         content:
 *           application/json:
 *             schema:
 *               $ref: "#/components/schemas/ErrorResponse"
 */
router.post("/create-room", async (req, res) => {
  try {
    const { hostName } = req.body || {};
    if (!hostName) return res.status(400).json({ error: "hostName is required" });

    const roomId = genRoomId();

    // Create meeting immediately (reserve)
    const meeting = await createMeeting({ roomId });
    meetingStore.set(roomId, meeting);

    // Create lobby room + hostKey
    const room = lobbyStore.ensureRoom(roomId);
    lobbyStore.setMeeting(roomId, meeting);

    return res.json({ roomId, hostKey: room.hostKey });
  } catch (err) {
    console.error("create-room error:", err);
    return res.status(500).json({ error: err?.message || "Failed to create room" });
  }
});


/**
 * Allows the host to join the meeting room using their hostKey authentication.
 * Returns Meeting details and Attendee credentials with immediate access.
 * 
 * POST /api/meetings/:roomId/host-join
 * body: { hostName, hostKey }
 * -> { Meeting, Attendee }
 * 
 * @openapi
 * /api/meetings/{roomId}/host-join:
 *   post:
 *     summary: Host joins a room
 *     tags: [Meetings]
 *     parameters:
 *       - in: path
 *         name: roomId
 *         required: true
 *         schema:
 *           type: string
 *         description: The ID of the room to join
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             $ref: "#/components/schemas/HostJoinRequest"
 *     responses:
 *       200:
 *         description: Host joined the room
 *         content:
 *           application/json:
 *             schema:
 *               type: object
 *               properties:
 *                 Meeting:
 *                   type: object
 *                 Attendee:
 *                   type: object
 *       400:
 *         description: Validation error
 *         content:
 *           application/json:
 *             schema:
 *               $ref: "#/components/schemas/ErrorResponse"
 *       401:
 *         description: Unauthorized
 *         content:
 *           application/json:
 *             schema:
 *               $ref: "#/components/schemas/ErrorResponse"
 */
router.post("/:roomId/host-join", async (req, res) => {
  try {
    const { roomId } = req.params;
    const { hostName, hostKey } = req.body || {};
    if (!hostName) return res.status(400).json({ error: "hostName is required" });

    const auth = assertHost(roomId, hostKey);
    if (!auth.ok) return res.status(401).json({ error: auth.err });

    let meeting = meetingStore.get(roomId);
    if (!meeting) {
      meeting = await createMeeting({ roomId });
      meetingStore.set(roomId, meeting);
      lobbyStore.setMeeting(roomId, meeting);
    }

    const attendee = await createAttendee({
      meetingId: meeting.MeetingId,
      name: `${hostName} (Host)`,
    });

    return res.json({ Meeting: meeting, Attendee: attendee });
  } catch (err) {
    console.error("host-join error:", err);
    return res.status(500).json({ error: err?.message || "Failed to host-join" });
  }
});


/**
 * Creates a lobby join request for a participant to access the meeting room.
 * Returns requestId and status for tracking approval by the host.
 * 
 * POST /api/meetings/:roomId/requests
 * body: { name }
 * -> { requestId, status }
 */
router.post("/:roomId/requests", async (req, res) => {
  try {
    const { roomId } = req.params;
    const { name } = req.body || {};
    if (!name) return res.status(400).json({ error: "name is required" });

    // ensure meeting exists (room must exist)
    const meeting = meetingStore.get(roomId);
    if (!meeting) return res.status(404).json({ error: "Room not found" });

    lobbyStore.ensureRoom(roomId);
    const r = lobbyStore.createRequest(roomId, name);

    // ✅ Notify host via WebSocket
    const notified = notifyHost(roomId, {
      action: "joinRequest",
      data: {
        requestId: r.requestId,
        name: r.name,
        timestamp: r.timestamp,
      },
    });

    if (notified) {
      console.log(`Notified host of join request: ${r.requestId} from ${r.name}`);
    } else {
      console.log(`Host not connected for room ${roomId}, notification skipped`);
    }

    return res.json({ requestId: r.requestId, status: r.status });
  } catch (err) {
    console.error("create request error:", err);
    return res.status(500).json({ error: err?.message || "Failed to create request" });
  }
});

/**
 * Polls the status of a participant's lobby join request.
 * Returns pending, approved with meeting credentials, or rejected status.
 * 
 * GET /api/meetings/:roomId/requests/:requestId
 * -> pending | approved {Meeting,Attendee} | rejected
 */
router.get("/:roomId/requests/:requestId", async (req, res) => {
  try {
    const { roomId, requestId } = req.params;

    const room = lobbyStore.getRoom(roomId);
    if (!room) return res.status(404).json({ error: "Room not found" });

    const r = room.requests.get(requestId);
    if (!r) return res.status(404).json({ error: "Request not found" });

    if (r.status === "pending") return res.json({ status: "pending" });
    if (r.status === "rejected") return res.json({ status: "rejected" });

    // approved => create attendee NOW and return JoinToken
    let meeting = meetingStore.get(roomId) || room.meeting;
    if (!meeting) return res.status(404).json({ error: "Meeting not found" });

    // create attendee only once (cache)
    if (!r.attendee) {
      r.attendee = await createAttendee({ meetingId: meeting.MeetingId, name: r.name });
    }

    return res.json({ status: "approved", Meeting: meeting, Attendee: r.attendee });
  } catch (err) {
    console.error("poll request error:", err);
    return res.status(500).json({ error: err?.message || "Failed to poll status" });
  }
});

/**
 * Lists all pending lobby join requests for the host to review.
 * Requires hostKey authentication to access the pending requests list.
 * 
 * GET /api/meetings/:roomId/requests?hostKey=...
 */
router.get("/:roomId/requests", async (req, res) => {
  try {
    const { roomId } = req.params;
    const hostKey = req.query.hostKey;

    const auth = assertHost(roomId, hostKey);
    if (!auth.ok) return res.status(401).json({ error: auth.err });

    const pending = lobbyStore.listPending(roomId);
    return res.json({ roomId, pending });
  } catch (err) {
    console.error("list pending error:", err);
    return res.status(500).json({ error: err?.message || "Failed to list pending" });
  }
});

/**
 * Approves a participant's lobby join request, granting them access to the meeting.
 * Requires hostKey authentication to approve the request.
 * 
 * POST /api/meetings/:roomId/requests/:requestId/approve
 * body: { hostKey }
 */
router.post("/:roomId/requests/:requestId/approve", async (req, res) => {
  try {
    const { roomId, requestId } = req.params;
    const hostKey = req.body?.hostKey || req.query.hostKey;

    const auth = assertHost(roomId, hostKey);
    if (!auth.ok) return res.status(401).json({ error: auth.err });

    const r = lobbyStore.approve(roomId, requestId);
    if (!r) return res.status(404).json({ error: "Request not found" });

    console.log(`Approved join request: ${requestId} for room ${roomId}`);
    return res.json({ ok: true, requestId, status: r.status });
  } catch (err) {
    console.error("approve error:", err);
    return res.status(500).json({ error: err?.message || "Failed to approve" });
  }
});

/**
 * Rejects a participant's lobby join request, denying them access to the meeting.
 * Requires hostKey authentication to reject the request.
 * 
 * POST /api/meetings/:roomId/requests/:requestId/reject
 * body: { hostKey }
 */
router.post("/:roomId/requests/:requestId/reject", async (req, res) => {
  try {
    const { roomId, requestId } = req.params;
    const hostKey = req.body?.hostKey || req.query.hostKey;

    const auth = assertHost(roomId, hostKey);
    if (!auth.ok) return res.status(401).json({ error: auth.err });

    const r = lobbyStore.reject(roomId, requestId);
    if (!r) return res.status(404).json({ error: "Request not found" });

    console.log(`Rejected join request: ${requestId} for room ${roomId}`);
    return res.json({ ok: true, requestId, status: r.status });
  } catch (err) {
    console.error("reject error:", err);
    return res.status(500).json({ error: err?.message || "Failed to reject" });
  }
});

/**
 * Retrieves the list of all attendees currently in the meeting room.
 * Returns attendee count and details for each participant.
 * 
 * GET /api/meetings/:roomId/attendees-list
 */
router.get("/:roomId/attendees-list", async (req, res) => {
  try {
    const { roomId } = req.params;

    const meeting = meetingStore.get(roomId);
    if (!meeting) return res.status(404).json({ error: "Meeting not found" });

    const attendees = await listAttendees({ meetingId: meeting.MeetingId });

    const result = attendees.map((a) => {
      let nm = a.ExternalUserId || "Participant";
      if (nm.includes("-")) nm = nm.split("-").slice(0, -1).join("-");
      return { attendeeId: a.AttendeeId, name: nm, externalUserId: a.ExternalUserId };
    });

    return res.json({ roomId, count: result.length, attendees: result });
  } catch (err) {
    console.error("attendees-list error:", err);
    return res.status(500).json({ error: err?.message || "Failed to list attendees" });
  }
});

router.post("/:roomId/leave", async (req, res) => {
  try {
    const { roomId } = req.params;
    const { attendeeId, leaveScope = "self", hostKey, byName } = req.body || {};
    const scope = String(leaveScope || "self").toLowerCase() === "all" ? "all" : "self";

    const meeting = meetingStore.get(roomId) || lobbyStore.getRoom(roomId)?.meeting;
    if (!meeting?.MeetingId) {
      return res.json({ ok: true, roomId, leaveScope: scope, removed: false, reason: "meeting-not-found" });
    }

    if (scope === "all") {
      const auth = assertHost(roomId, hostKey);
      if (!auth.ok) return res.status(401).json({ error: auth.err });

      const attendees = await listAttendees({ meetingId: meeting.MeetingId });
      const deletions = await Promise.allSettled(
        (attendees || []).map((a) =>
          deleteAttendee({ meetingId: meeting.MeetingId, attendeeId: a.AttendeeId })
        )
      );

      const removedCount = deletions.filter((r) => r.status === "fulfilled").length;

      notifyRoom(roomId, {
        action: "forceLeave",
        data: {
          reason: "host-ended-meeting",
          byName: byName || "Host",
        },
      });

      return res.json({ ok: true, roomId, leaveScope: "all", removedCount });
    }

    if (!attendeeId) return res.status(400).json({ error: "attendeeId is required" });

    try {
      await deleteAttendee({ meetingId: meeting.MeetingId, attendeeId: String(attendeeId).trim() });
    } catch (err) {
      const code = err?.name || err?.Code || err?.code;
      if (code !== "NotFoundException" && code !== "ResourceNotFoundException") throw err;
      return res.json({ ok: true, roomId, attendeeId, leaveScope: "self", removed: false, reason: "attendee-not-found" });
    }

    return res.json({ ok: true, roomId, attendeeId, leaveScope: "self" });
  } catch (err) {
    console.error("leave error:", err);
    return res.status(500).json({ error: err?.message || "Failed to leave" });
  }
});

export default router;
