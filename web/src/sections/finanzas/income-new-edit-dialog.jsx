import dayjs from 'dayjs';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Dialog from '@mui/material/Dialog';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { createIncome, updateIncome } from 'src/actions/incomes';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

import { useClubFinance } from './use-club-finance';
import {
  incomeToForm,
  incomePayload,
  emptyIncomeForm,
  incomeFormError,
  INCOME_CATEGORIES,
} from './income-logic';

// ----------------------------------------------------------------------
// Nuevo / editar ingreso: fecha, monto, cuenta a la que entró, categoría, detail y (opcional) la
// categoría del club a la que corresponde. Las reglas están en income-logic.js (las mismas de la API).

export function IncomeNewEditDialog({ open, onClose, currentIncome, bankAccounts }) {
  const { t } = useTranslation();
  const { categories } = useClubFinance();
  const today = dayjs().format('YYYY-MM-DD');
  // Una llave por formulario abierto (igual que el pago de un egreso).
  const [idempotencyKey] = useState(() => crypto.randomUUID());

  const initial = currentIncome ? incomeToForm(currentIncome) : emptyIncomeForm(today);
  const methods = useForm({
    defaultValues: { ...initial, date: dayjs(initial.date).valueOf() },
  });

  const {
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  // Al editar se muestra también la cuenta actual aunque esté inactiva (la API solo la exige al cambiarla).
  const accountOptions = bankAccounts.filter(
    (account) => account.is_active !== false || account.id === currentIncome?.bank_account_id
  );

  const onSubmit = handleSubmit(async (data) => {
    const form = { ...data, date: data.date ? dayjs(data.date).format('YYYY-MM-DD') : '' };
    const problem = incomeFormError(form, today);
    if (problem) {
      toast.error(t(problem));
      return;
    }
    try {
      if (currentIncome) {
        // Si otro admin lo cambió desde que se abrió el formulario, la API responde 409.
        await updateIncome(currentIncome.id, {
          ...incomePayload(form),
          expected_version: currentIncome.version,
        });
      } else {
        // La misma llave en cada reintento de este formulario: la API no guarda el ingreso dos veces.
        await createIncome({ ...incomePayload(form), idempotency_key: idempotencyKey });
      }
      toast.success(t(currentIncome ? 'update_success' : 'create_success'));
      onClose();
    } catch (error) {
      toast.error(error?.message || t('label_income_error_save'));
    }
  });

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <Form methods={methods} onSubmit={onSubmit}>
        <DialogTitle>{t(currentIncome ? 'label_edit_income' : 'label_add_income')}</DialogTitle>

        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Field.DatePicker
              name="date"
              label={t('label_income_date')}
              maxDate={dayjs().add(1, 'day')}
            />

            <Field.Text
              name="amount"
              type="number"
              label={t('label_income_amount')}
              inputProps={{ min: 0, step: 'any' }}
            />

            <Field.Select name="bankAccountId" label={t('label_income_account')}>
              {accountOptions.map((account) => (
                <MenuItem key={account.id} value={account.id}>
                  {account.name}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.Select name="category" label={t('label_income_category')}>
              {INCOME_CATEGORIES.map((category) => (
                <MenuItem key={category} value={category}>
                  {category}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.Text name="detail" label={t('label_income_detail')} multiline minRows={2} />

            <Field.Select name="workspaceId" label={t('label_income_club_category')}>
              <MenuItem value="">{t('label_income_no_club_category')}</MenuItem>
              {categories.map((category) => (
                <MenuItem key={category.id} value={category.id}>
                  {category.name}
                </MenuItem>
              ))}
            </Field.Select>
          </Stack>
        </DialogContent>

        <DialogActions>
          <Button variant="soft" color="inherit" onClick={onClose}>
            {t('label_close')}
          </Button>
          <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
            {t('label_save')}
          </LoadingButton>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
