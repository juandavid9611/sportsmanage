// ----------------------------------------------------------------------

// label values below are i18n keys, resolved via t() at render time.
export const CLUB_EVENT_PUBLISH_OPTIONS = [
  { label: 'label_published', value: 'published' },
  { label: 'draft', value: 'draft' },
];

// label === value here since these values are stored/matched as-is (clubEvent.services).
// 'training'/'match' resolve through the existing generic keys; proper nouns
// (league/workspace names) fall through t()'s missing-key fallback unchanged.
export const CLUB_EVENT_SERVICE_OPTIONS = [
  { label: 'Vittoria Masculino', value: 'Vittoria Masculino' },
  { label: 'Vittoria Femenino', value: 'Vittoria Femenino' },
  { label: 'Liga Tradicional', value: 'Liga Tradicional' },
  { label: 'training', value: 'training' },
  { label: 'match', value: 'match' },
];
