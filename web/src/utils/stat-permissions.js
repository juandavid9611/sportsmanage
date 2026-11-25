// Who may edit a player's match/event stats (goals, assists, cards, MVP, late, approved) and the call-up.
// Mirrors the API (`EDITORS` / `MANAGERS` in api/api/events.py: admin and coach); the API still enforces it,
// this only keeps the controls read-only for everybody else (role `user`, i.e. players).
export function canEditStats(workspaceRole) {
  return workspaceRole === 'admin' || workspaceRole === 'coach';
}

// A refused write (HTTP 403), as thrown by axios.
export function isForbiddenError(error) {
  return error?.response?.status === 403 || error?.status === 403;
}
