import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useFormContext } from 'react-hook-form';

import Stack from '@mui/material/Stack';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';

import { isAccountActive } from 'src/utils/bank-account';

import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Field } from 'src/components/hook-form';

// ----------------------------------------------------------------------

export function InvoiceNewEditStatusDate({ disableFields, accountAlreadyPaid }) {
  const { t } = useTranslation();
  const { watch, setValue } = useFormContext();
  const { selectedWorkspace } = useWorkspace();
  // Cuentas de TODO el club (finanzas del club): se puede acreditar a cualquiera desde cualquier categoría.
  const { bankAccounts } = useGetBankAccounts(!!selectedWorkspace?.id);

  const values = watch();
  const selectableAccounts = bankAccounts.filter(
    (account) => isAccountActive(account) || account.id === values.accountId
  );

  // Al pasar a pagado la cuenta es obligatoria (club con cuentas activas). Solo se preselecciona si el club tiene
  // UNA cuenta activa; con varias queda vacía para que el admin elija a conciencia.
  const activeAccounts = bankAccounts.filter(isAccountActive);
  const needsDefault =
    values.status === 'paid' &&
    !accountAlreadyPaid &&
    !values.accountId &&
    activeAccounts.length === 1;
  const defaultAccountId = needsDefault ? activeAccounts[0].id : '';
  useEffect(() => {
    if (needsDefault && defaultAccountId) {
      setValue('accountId', defaultAccountId, { shouldValidate: true });
    }
  }, [needsDefault, defaultAccountId, setValue]);

  return (
    <Stack
      spacing={2}
      direction={{ xs: 'column', sm: 'row' }}
      sx={{ p: 3, bgcolor: 'background.neutral' }}
    >
      <Field.Text
        disabled
        name="invoiceId"
        label={`${t('invoice')} ID`}
        value={`PR-${values.paymentRequestId?.slice(-6) || '1996JD'}`}
      />

      {/* 'partial' lo calcula el backend al aprobar un abono — no es una opción
          que el admin pueda elegir a mano, así que se muestra como texto. */}
      {values.status === 'partial' ? (
        <TextField
          disabled
          fullWidth
          label={t('status')}
          value={t('partial')}
          InputLabelProps={{ shrink: true }}
        />
      ) : (
        <Field.Select
          disabled={disableFields}
          fullWidth
          name="status"
          label={t('status')}
          InputLabelProps={{ shrink: true }}
        >
          {['paid', 'pending', 'overdue', 'approval_pending'].map((option) => (
            <MenuItem key={option} value={option} sx={{ textTransform: 'capitalize' }}>
              {t(option)}
            </MenuItem>
          ))}
        </Field.Select>
      )}

      <Field.DatePicker name="createDate" label={t('create_date')} disabled={disableFields} />
      <Field.DatePicker name="dueDate" label={t('due_date')} disabled={disableFields} />

      {values.status === 'paid' && (
        <Field.Select
          // Solo tiene efecto al momento de pasar a pagado — si ya estaba
          // pagado antes de esta edición, cambiarlo acá no mueve nada en el
          // backend, así que se deja de solo lectura para no sugerir que sí.
          disabled={disableFields || accountAlreadyPaid}
          fullWidth
          name="accountId"
          label={t('label_account')}
        >
          {selectableAccounts.map((account) => (
            <MenuItem key={account.id} value={account.id}>
              {account.name}
            </MenuItem>
          ))}
        </Field.Select>
      )}
    </Stack>
  );
}
