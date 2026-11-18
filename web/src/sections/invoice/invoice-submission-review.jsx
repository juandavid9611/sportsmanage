import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import { LoadingButton } from '@mui/lab';
import Button from '@mui/material/Button';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import InputAdornment from '@mui/material/InputAdornment';

import { fCurrency } from 'src/utils/format-number';

import { getReviewAmountError, getInitialReviewAmount } from './installment-amounts';

// ----------------------------------------------------------------------

// Un abono por revisar (solo admin): comprobantes + campo "Monto recibido" + Aprobar / Rechazar.
// El jugador no elige monto; el admin escribe lo que de verdad se transfirió. Rechazar no pide monto.
export function InvoiceSubmissionReview({
  submission,
  installmentsEnabled,
  isLast,
  remainingBalance,
  loading,
  onApprove,
  onReject,
}) {
  const { t } = useTranslation();
  const rules = { installmentsEnabled, isLast, remainingBalance };

  const [amount, setAmount] = useState(() => getInitialReviewAmount(submission, rules));
  const [touched, setTouched] = useState(false);

  const errorKey = getReviewAmountError(amount, rules);
  const showError = touched && !!errorKey;
  const forcedFullBalance = !installmentsEnabled || isLast;

  const handleApprove = () => {
    setTouched(true);
    if (errorKey) return;
    onApprove(submission.id, Number(amount));
  };

  return (
    <Stack
      spacing={1.5}
      sx={{ p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
    >
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
        {(submission.fileNames || []).map((name, index) => (
          <Chip
            key={name}
            size="small"
            variant="soft"
            label={name}
            {...(submission.images?.[index] && {
              component: 'a',
              href: submission.images[index],
              target: '_blank',
              rel: 'noopener noreferrer',
              clickable: true,
            })}
          />
        ))}
      </Stack>

      <TextField
        size="small"
        type="number"
        label={t('label_installment_amount')}
        inputProps={{ min: 0, step: 'any' }}
        value={amount}
        onChange={(event) => setAmount(event.target.value)}
        onBlur={() => setTouched(true)}
        disabled={loading}
        error={showError}
        helperText={
          showError
            ? t(errorKey)
            : `${t('label_installment_review_hint')} ${t('label_remaining_balance')}: ${fCurrency(remainingBalance)}`
        }
        InputLabelProps={{ shrink: true }}
        InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
      />

      {forcedFullBalance && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('label_installment_last')}
        </Typography>
      )}

      <Stack direction="row" spacing={1} justifyContent="flex-end">
        <Button
          variant="soft"
          color="error"
          disabled={loading}
          onClick={() => onReject(submission.id)}
        >
          {t('label_installment_reject')}
        </Button>
        <LoadingButton variant="contained" loading={loading} onClick={handleApprove}>
          {t('label_installment_approve')}
        </LoadingButton>
      </Stack>
    </Stack>
  );
}
