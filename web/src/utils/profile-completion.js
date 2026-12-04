// Personal data the club needs from every player. A player whose profile leaves any of these blank is asked to
// complete it before using the app (see ProfileCompletionGate). `labelKey` is the i18n key of the field's label.
// The shirt number is left out on purpose: the form defaults it to 0, so a blank one cannot be told from a real 0.

export const REQUIRED_PROFILE_FIELDS = [
  { key: 'name', labelKey: 'full_name' },
  { key: 'identityCardNumber', labelKey: 'identity_card' },
  { key: 'phoneNumber', labelKey: 'phone_number' },
  { key: 'address', labelKey: 'address' },
  { key: 'rh', labelKey: 'rh' },
  { key: 'eps', labelKey: 'eps' },
  { key: 'emergencyContactName', labelKey: 'label_profile_emergency_contact_name' },
  { key: 'emergencyContactPhoneNumber', labelKey: 'label_profile_emergency_contact_phone' },
  { key: 'emergencyContactRelationship', labelKey: 'label_profile_emergency_contact_relationship' },
];

function isBlank(value) {
  return value === null || value === undefined || String(value).trim() === '';
}

// The required fields this user has left blank, in form order. An unloaded user (null) has none missing.
export function getMissingProfileFields(user) {
  if (!user) return [];
  return REQUIRED_PROFILE_FIELDS.filter(({ key }) => isBlank(user[key]));
}

// Only players (role 'user') of a club account are asked; admins, coaches, team owners and tournament accounts
// are not.
export function shouldAskProfileCompletion({ role, accountType }) {
  return role === 'user' && accountType === 'club';
}
