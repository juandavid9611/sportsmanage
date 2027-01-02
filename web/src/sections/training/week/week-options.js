// Values the API accepts; their texts are `training_week_type_*`, `training_orientation_*` and `training_load_*`.
export const WEEK_TYPES = ['introductory', 'loading', 'impact', 'competitive', 'recovery', 'congested', 'no_match'];
export const ORIENTATIONS = ['recovery', 'strength', 'endurance', 'speed', 'activation', 'technical', 'rest'];
export const LOADS = ['low', 'medium', 'high'];

export const LOAD_COLOR = { low: 'success', medium: 'warning', high: 'error' };
export const STATUS_COLOR = { draft: 'default', sent: 'warning', approved: 'success', rejected: 'error' };

export const LABEL_COLOR = (offset) => {
  if (offset === 0) return 'primary';
  return offset > 0 ? 'success' : 'info';
};

export const OUTCOME_COLOR = { done: 'success', partial: 'warning', not_done: 'error' };
