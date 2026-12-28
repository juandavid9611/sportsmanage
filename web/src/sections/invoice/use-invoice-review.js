import { mutate } from 'swr';
import { useState, useCallback } from 'react';
import { useTranslation } from 'react-i18next';

import { useAccountType } from 'src/hooks/use-account-type';

import { endpoints } from 'src/utils/axios';
import { accountTypeUsesBankAccounts } from 'src/utils/account-type';

import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { reviewPaymentSubmission } from 'src/actions/paymentRequest';

import { toast } from 'src/components/snackbar';

import { isLastInstallment, sumPendingAmounts, getRemainingBalance } from './installment-amounts';
import {
  REVIEW_OUTCOME,
  isReviewSettled,
  getReviewMessageKey,
  classifyReviewOutcome,
} from './review-outcome';

// ----------------------------------------------------------------------

// Todo lo que necesita el bloque de revisión de abonos (InvoiceSubmissionReview) a partir del detalle
// de un cobro: saldo, abonos por revisar, cuentas del club y la llamada de aprobar/rechazar. Lo usan el
// formulario de edición del cobro y el panel de revisión de la lista, para que las reglas sean las mismas.
//
// El backend de payment_requests habla camelCase: paidAmount, allowInstallments, maxInstallments, y el
// detalle trae `submissions` con { id, amount, fileNames, images (URLs firmadas), status }. La lista no
// trae `submissions`, solo el GET por id.
export function useInvoiceReview(invoice) {
  const { t } = useTranslation();
  const { selectedWorkspace } = useWorkspace();

  // Las cuentas bancarias son solo de clubes (la API responde 403 en cuentas de torneo): ahí ni se piden.
  // Son las de TODO el club (finanzas del club): un abono se acredita a cualquiera de ellas.
  const usesAccounts = accountTypeUsesBankAccounts(useAccountType());
  const { bankAccounts, bankAccountsLoading, bankAccountsError } = useGetBankAccounts(
    usesAccounts && !!selectedWorkspace?.id
  );

  const paidAmount = invoice?.paidAmount || 0;
  const remainingBalance = getRemainingBalance(invoice?.totalAmount, paidAmount);
  const installmentsEnabled = !!invoice?.allowInstallments;
  const isFullyPaid = invoice?.status === 'paid' || remainingBalance <= 0;
  const pendingSubmissions = (invoice?.submissions || []).filter(
    (submission) => submission.status === 'pending_review'
  );
  // Los abonos nuevos no traen monto (amount: null): el jugador solo sube el comprobante y el admin escribe
  // el monto al revisar. Solo los abonos viejos traen un monto, que cuenta como "en revisión".
  const pendingSubmittedTotal = sumPendingAmounts(pendingSubmissions);
  const hasPendingReview = pendingSubmissions.length > 0;

  // La última cuota (la que cierra maxInstallments) debe cubrir todo el saldo. Cuentan los abonos aprobados
  // y los que esperan revisión (incluido el que se revisa); uno rechazado libera su cuota.
  const isLast = isLastInstallment({
    installmentsEnabled,
    maxInstallments: invoice?.maxInstallments,
    submissions: invoice?.submissions,
  });

  const [reviewingId, setReviewingId] = useState(null);

  // Aprobar lleva el monto que escribió el admin y la cuenta del club donde entra el dinero; rechazar no
  // pide ni monto ni cuenta. Devuelve true si el cobro quedó con esa decisión (nueva o ya registrada).
  //  - replayed: la decisión ya existía; se avisa distinto, nunca como una aprobación nueva.
  //  - 409: ya se decidió lo contrario o el cobro cambió; se avisa y se refresca el cobro en pantalla.
  const review = useCallback(
    async (submissionId, approve, amount, bankAccountId) => {
      setReviewingId(submissionId);
      let outcome;
      let failure;
      try {
        const result = await reviewPaymentSubmission({
          id: invoice.id,
          submissionId,
          approve,
          workspaceId: invoice?.group || selectedWorkspace?.id,
          orderId: invoice.orderId,
          amount,
          accountId: bankAccountId,
        });
        outcome = classifyReviewOutcome({ result });
      } catch (error) {
        failure = error;
        outcome = classifyReviewOutcome({ error });
      } finally {
        setReviewingId(null);
      }

      const messageKey = getReviewMessageKey(outcome, approve);
      if (outcome === REVIEW_OUTCOME.REPLAYED) toast.info(t(messageKey));
      else if (outcome === REVIEW_OUTCOME.CONFLICT) {
        toast.warning(t(messageKey));
        mutate((key) => typeof key === 'string' && key.startsWith(endpoints.paymentRequests));
      } else if (outcome === REVIEW_OUTCOME.ERROR) toast.error(failure.message);
      else toast.success(t(messageKey));

      return isReviewSettled(outcome);
    },
    [invoice?.id, invoice?.group, invoice?.orderId, selectedWorkspace?.id, t]
  );

  return {
    usesAccounts,
    bankAccounts,
    accountsReady: !usesAccounts || (!bankAccountsLoading && !bankAccountsError),
    accountsError: usesAccounts && !!bankAccountsError,
    paidAmount,
    remainingBalance,
    installmentsEnabled,
    isFullyPaid,
    pendingSubmissions,
    pendingSubmittedTotal,
    hasPendingReview,
    isLast,
    reviewingId,
    review,
  };
}
