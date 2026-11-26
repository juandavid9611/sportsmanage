import { useTranslation } from 'react-i18next';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Typography from '@mui/material/Typography';

import { fDateTime } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import { Iconify } from 'src/components/iconify';

import { getInstallmentSummary, sortSubmissionsByDate } from './installment-amounts';

// ----------------------------------------------------------------------

const STATUS = {
  pending_review: { label: 'label_installment_status_review', color: 'warning' },
  approved: { label: 'label_installment_status_approved', color: 'success' },
  rejected: { label: 'label_installment_status_rejected', color: 'error' },
};

// Resumen de cuotas + historial de abonos (solo lectura). Lo ven el jugador y el admin.
export function InvoiceInstallmentsSummary({ maxInstallments, submissions, remainingBalance }) {
  const { t } = useTranslation();
  const { max, used, left, state } = getInstallmentSummary({
    maxInstallments,
    submissions,
    remainingBalance,
  });
  const history = sortSubmissionsByDate(submissions);

  const notice = {
    paid: { severity: 'success', text: t('label_installments_paid_msg') },
    exhausted: { severity: 'warning', text: t('label_installments_exhausted_msg') },
    last: { severity: 'info', text: t('label_installments_last_msg') },
  }[state];

  return (
    <Stack spacing={2}>
      <Stack
        spacing={0.5}
        sx={{ p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
      >
        <Typography variant="subtitle2">
          {t('label_installments_allowed')}: {max}
        </Typography>
        <Typography variant="body2">
          {t('label_installments_used')}: {used} {t('label_of')} {max}
        </Typography>
        {state !== 'paid' && (
          <Typography variant="body2">
            {left === 0 && t('label_installments_none_left')}
            {left === 1 && t('label_installments_left_single')}
            {left > 1 && t('label_installments_left_many', { count: left })}
          </Typography>
        )}
      </Stack>

      {notice && (
        <Alert severity={notice.severity} icon={false}>
          {notice.text}
        </Alert>
      )}

      {history.length > 0 && (
        <Stack spacing={1}>
          <Typography variant="subtitle2">{t('label_installments_history')}</Typography>
          {history.map((submission) => {
            const status = STATUS[submission.status] || STATUS.pending_review;
            return (
              <Stack
                key={submission.id}
                direction="row"
                alignItems="center"
                spacing={1.5}
                sx={{
                  p: 1.5,
                  borderRadius: 1,
                  bgcolor: (theme) => theme.palette.background.neutral,
                }}
              >
                <Iconify icon="solar:bill-list-bold" width={20} sx={{ color: 'text.secondary' }} />
                <Stack sx={{ flexGrow: 1, minWidth: 0 }}>
                  <Typography variant="subtitle2" noWrap>
                    {submission.amount != null
                      ? fCurrency(submission.amount)
                      : t('label_installment_amount_pending')}
                  </Typography>
                  {submission.submittedAt && (
                    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                      {fDateTime(submission.submittedAt)}
                    </Typography>
                  )}
                </Stack>
                <Chip size="small" variant="soft" color={status.color} label={t(status.label)} />
              </Stack>
            );
          })}
        </Stack>
      )}
    </Stack>
  );
}
