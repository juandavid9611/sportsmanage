// Lo que cada quien puede hacer con una sesión. La API aplica las mismas reglas; aquí solo se
// decide qué botones mostrar. Sin dependencias, para probarlo con `node --test`.

const STAFF_ROLES = ['coach', 'admin', 'team_owner'];
const REVIEWER_ROLES = ['admin', 'team_owner'];
const EDITABLE_STATUSES = ['draft', 'rejected'];

export const isTrainingStaff = (role) => STAFF_ROLES.includes(role);
export const isTrainingReviewer = (role) => REVIEWER_ROLES.includes(role);

export function getSessionAccess(session, { role, userId, selfReviewEnabled = false }) {
  const editable = EDITABLE_STATUSES.includes(session?.status);
  const isAuthor = !!userId && session?.createdBy === userId;
  // Una sesión guardada sin autor queda abierta para el cuerpo técnico.
  const ownsIt = isAuthor || (!!session && !session.createdBy);
  // Una sesión de una semana se entrega y se revisa con su semana, no suelta.
  const alone = !session?.microcycleId;
  const pendingReview = alone && isTrainingReviewer(role) && session?.status === 'sent';

  return {
    canEdit: isTrainingStaff(role) && editable && ownsIt,
    canSend: alone && isTrainingStaff(role) && editable && ownsIt,
    canReview: pendingReview && (!isAuthor || selfReviewEnabled),
    // Le tocaría revisarla, pero es suya y el club no lo permite.
    selfReviewBlocked: pendingReview && isAuthor && !selfReviewEnabled,
    canReassign: alone && role === 'admin' && editable,
  };
}
