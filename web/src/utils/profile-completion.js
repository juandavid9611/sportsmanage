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

// The hook behind the gate (useProfileCompletionAsked), without React: the role of the ACTIVE account comes from
// `accountsRoles`, the categories' roles from `workspaces`. Nobody is asked before the user has loaded.
export function isProfileCompletionAsked({ user, accountType, workspaces }) {
  if (!user?.id) return false;
  const accountRole = user.accountsRoles?.[user.activeAccountId];
  return shouldAskProfileCompletion({ accountRole, workspaces, accountType });
}

// The default the form shows for a profile without a shirt number. It is only a placeholder: see
// buildProfileUpdate.
export const DEFAULT_SHIRT_NUMBER = '0';

// The body the profile form PUTs. A player who never had a shirt number sees the default "0"; if they leave it
// there, the number is not sent, so the profile keeps having none instead of looking assigned (the API leaves a
// missing shirtNumber alone). Any number they type, or one the profile already had, is sent.
export function buildProfileUpdate(data, currentUser) {
  const update = { ...data, email: data.email.toLowerCase(), status: currentUser.status };
  if (isBlankProfileValue(currentUser.shirtNumber) && update.shirtNumber === DEFAULT_SHIRT_NUMBER) {
    delete update.shirtNumber;
  }
  return update;
}

// Saves the profile and waits for the profile cache (the SWR key the gate reads) to refresh before resolving, so
// whatever the form does next (leave the page) already sees the complete profile and the gate does not flash.
export async function saveProfile({ userId, update, updateUser, revalidateUser }) {
  await updateUser(userId, update);
  await revalidateUser(userId);
}
