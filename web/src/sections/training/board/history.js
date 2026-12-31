// Undo and redo of the board: a list of past drawings and one of undone ones. Pure functions.

const MAX_STEPS = 50;

export const EMPTY_HISTORY = { past: [], future: [] };

// Called with the drawing as it is before a change, once per gesture: one drag is one step.
export const record = (history, current) => ({ past: [...history.past.slice(1 - MAX_STEPS), current], future: [] });

export function undo({ past, future }, current) {
  if (!past.length) return null;
  return { drawing: past[past.length - 1], history: { past: past.slice(0, -1), future: [...future, current] } };
}

export function redo({ past, future }, current) {
  if (!future.length) return null;
  return { drawing: future[future.length - 1], history: { past: [...past, current], future: future.slice(0, -1) } };
}
