import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Link from '@mui/material/Link';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import { LoadingButton } from '@mui/lab';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import InputAdornment from '@mui/material/InputAdornment';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';
import { isAccountActive } from 'src/utils/bank-account';

import {
  getReviewAmountError,
  getReviewAccountError,
  getInitialReviewAmount,
  getDefaultReviewAccountId,
} from './installment-amounts';

// ----------------------------------------------------------------------

// Un abono por revisar (solo admin): comprobantes + "Monto recibido" + cuenta del club + Aprobar / Rechazar.
// El jugador no elige monto; el admin escribe lo que de verdad se transfirió y elige la cuenta del club
// donde entra (obligatoria si el club tiene cuentas activas). Rechazar no pide monto ni cuenta.
// `usesAccounts` es false en las cuentas de torneo: no usan cuentas bancarias, así que no se pide cuenta
// ni se avisa que el club no tiene.
export function InvoiceSubmissionReview({
  submission,
  installmentsEnabled,
  isLast,
  remainingBalance,
  usesAccounts = true,
  bankAccounts,
  accountsReady,
  accountsError,
  lastAccountId,
  loading,
  onApprove,
  onReject,
}) {
  const { t } = useTranslation();
  const rules = { installmentsEnabled, isLast, remainingBalance };

  const [amount, setAmount] = useState(() => getInitialReviewAmount(submission, rules));
  const [touched, setTouched] = useState(false);

  const activeAccounts = (bankAccounts || []).filter(isAccountActive);
  const [accountId, setAccountId] = useState(() =>
    getDefaultReviewAccountId(bankAccounts, lastAccountId)
  );
  // Las cuentas pueden terminar de cargar después de montar el componente: mientras el admin no
  // haya elegido nada, el valor por defecto se recalcula; una elección explícita no se pisa.
  const [accountTouched, setAccountTouched] = useState(false);
  const effectiveAccountId = accountTouched
    ? accountId
    : getDefaultReviewAccountId(bankAccounts, lastAccountId);
  const accountErrorKey = getReviewAccountError(bankAccounts, effectiveAccountId);

  const errorKey = getReviewAmountError(amount, rules);
  const showError = touched && !!errorKey;
  const forcedFullBalance = !installmentsEnabled || isLast;

  const handleApprove = () => {
    setTouched(true);
    if (errorKey || accountErrorKey) return;
    onApprove(submission.id, Number(amount), effectiveAccountId || undefined);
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

      {accountsReady && activeAccounts.length > 0 && (
        <TextField
          select
          size="small"
          label={t('label_installment_account')}
          value={effectiveAccountId}
          onChange={(event) => {
            setAccountId(event.target.value);
            setAccountTouched(true);
          }}
          disabled={loading}
          error={touched && !!accountErrorKey}
          helperText={touched && accountErrorKey ? t(accountErrorKey) : ''}
          InputLabelProps={{ shrink: true }}
        >
          {activeAccounts.map((account) => (
            <MenuItem key={account.id} value={account.id}>
              {account.name}
            </MenuItem>
          ))}
        </TextField>
      )}

      {usesAccounts && accountsReady && activeAccounts.length === 0 && (
        <Alert severity="info">
          {t('label_installment_no_accounts')}{' '}
          <Link component={RouterLink} href={paths.dashboard.finanzas.accounts} underline="always">
            {t('label_installment_create_account')}
          </Link>
        </Alert>
      )}

      {accountsError && (
        <Typography variant="caption" sx={{ color: 'error.main' }}>
          {t('label_installment_accounts_error')}
        </Typography>
      )}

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
        <LoadingButton
          variant="contained"
          loading={loading}
          disabled={!accountsReady}
          onClick={handleApprove}
        >
          {t('label_installment_approve')}
        </LoadingButton>
      </Stack>
    </Stack>
  );
}
