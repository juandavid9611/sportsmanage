// Personal data the club needs from every player. A player whose profile leaves any of these blank is asked to
// complete it before using the app (see ProfileCompletionGate). The profile form builds its validation for these
// fields from this same list, so whatever the form accepts the gate counts as filled.
// `labelKey` is the i18n key of the field's label and `requiredKey` the one of its "required" error.
// The shirt number is left out on purpose: the form defaults it to "0", so a blank one cannot be told from a real 0.

export const REQUIRED_PROFILE_FIELDS = [
  { key: 'name', labelKey: 'full_name', requiredKey: 'name_required' },
  { key: 'identityCardNumber', labelKey: 'identity_card', requiredKey: 'identity_card_required' },
  { key: 'phoneNumber', labelKey: 'phone_number', requiredKey: 'phone_number_required' },
  { key: 'address', labelKey: 'address', requiredKey: 'address_required' },
  { key: 'rh', labelKey: 'rh', requiredKey: 'rh_required' },
  { key: 'eps', labelKey: 'eps', requiredKey: 'eps_required' },
  {
    key: 'emergencyContactName',
    labelKey: 'label_profile_emergency_contact_name',
    requiredKey: 'emergency_contact_name_required',
  },
  {
    key: 'emergencyContactPhoneNumber',
    labelKey: 'label_profile_emergency_contact_phone',
    requiredKey: 'emergency_contact_phone_required',
  },
  {
    key: 'emergencyContactRelationship',
    labelKey: 'label_profile_emergency_contact_relationship',
    requiredKey: 'emergency_contact_relationship_required',
  },
];

// Same rule as the form (`zod.string().trim().min(1)`): only empty or whitespace-only text is blank. Numbers,
// including 0, are filled.
export function isBlankProfileValue(value) {
  return value === null || value === undefined || String(value).trim() === '';
}

// The required fields this user has left blank, in form order. An unloaded user (null) has none missing.
export function getMissingProfileFields(user) {
  if (!user) return [];
  return REQUIRED_PROFILE_FIELDS.filter(({ key }) => isBlankProfileValue(user[key]));
}

// A "player" is someone who is `user` in EVERY active membership of the active account: the account-level role
// (`accountsRoles`, which keeps only one membership per account) AND every category's role (`workspaces`, from
// GET /workspaces). Someone who is coach or admin in any category is not a player. While the categories have not
// loaded (`workspaces` empty) nobody counts as a player, so the gate fails open.
export function isPlayerOnly({ accountRole, workspaces }) {
  if (!workspaces?.length) return false;
  if (accountRole && accountRole !== 'user') return false;
  return workspaces.every((workspace) => workspace?.role === 'user');
}

// Only players of a club account are asked; admins, coaches, team owners and tournament accounts are not.
export function shouldAskProfileCompletion({ accountRole, workspaces, accountType }) {
  return accountType === 'club' && isPlayerOnly({ accountRole, workspaces });
}

// The gate never covers the page where the profile is filled in (query strings and sub-paths included).
export function isProfileEditPath(pathname, editPath) {
  return !!pathname && !!editPath && pathname.startsWith(editPath);
}

// Which notice the profile form shows above its fields, or null for none:
// - 'blocking': the player editing their own profile, who is blocked until it is complete.
// - 'neutral': anyone else on a club account (an admin editing someone, or a coach/admin on their own profile).
// Tournament accounts get none: these data may not apply to them.
export function profileNoticeKind({ missingCount, accountType, ownEditBlocked }) {
  if (!missingCount || accountType !== 'club') return null;
  return ownEditBlocked ? 'blocking' : 'neutral';
}
