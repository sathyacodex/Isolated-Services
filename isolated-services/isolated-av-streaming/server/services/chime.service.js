// backend/services/chime.service.js
import { v4 as uuidv4 } from "uuid"
import {
  ChimeSDKMeetingsClient,
  CreateMeetingCommand,
  CreateAttendeeCommand,
  ListAttendeesCommand,
  DeleteAttendeeCommand,
} from "@aws-sdk/client-chime-sdk-meetings"
import { env } from "../config/env.js"

const chimeClient = new ChimeSDKMeetingsClient({
  region: env.AWS_REGION,
});

// AWS limits: ExternalMeetingId and ExternalUserId <= 64
function toExternalMeetingId(roomId) {
  return String(roomId).slice(0, 64)
}

function toExternalUserId(name) {
  // Ensure uniqueness + limit
  return `${String(name).trim()}-${uuidv4()}`.slice(0, 64)
}

export async function createMeeting({ roomId }) {
  const cmd = new CreateMeetingCommand({
    ClientRequestToken: uuidv4(),
    MediaRegion: env.AWS_REGION,
    ExternalMeetingId: toExternalMeetingId(roomId),
  })

  const out = await chimeClient.send(cmd)
  if (!out?.Meeting) throw new Error("Chime CreateMeeting returned no Meeting")
  return out.Meeting
}

export async function createAttendee({ meetingId, name }) {
  const cmd = new CreateAttendeeCommand({
    MeetingId: meetingId,
    ExternalUserId: toExternalUserId(name),
  })

  const out = await chimeClient.send(cmd)
  if (!out?.Attendee) throw new Error("Chime CreateAttendee returned no Attendee")
  return out.Attendee
}

export async function listAttendees({ meetingId }) {
  const cmd = new ListAttendeesCommand({
    MeetingId: meetingId,
  })

  const out = await chimeClient.send(cmd)
  if (!out?.Attendees) throw new Error("Chime ListAttendees returned no Attendees")
  return out.Attendees
}

export async function deleteAttendee({ meetingId, attendeeId }) {
  const cmd = new DeleteAttendeeCommand({
    MeetingId: meetingId,
    AttendeeId: attendeeId,
  })

  await chimeClient.send(cmd)
  return { ok: true }
}