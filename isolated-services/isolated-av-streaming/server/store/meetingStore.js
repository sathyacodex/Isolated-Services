
// roomId -> Meeting object
const roomToMeeting = new Map()

export const meetingStore = {
  get(roomId) {
    return roomToMeeting.get(String(roomId))
  },
  set(roomId, meeting) {
    roomToMeeting.set(String(roomId), meeting)
  },
  has(roomId) {
    return roomToMeeting.has(String(roomId))
  },
  delete(roomId) {
    return roomToMeeting.delete(String(roomId))
  },
  // optional helper (debug)
  size() {
    return roomToMeeting.size
  },
}

