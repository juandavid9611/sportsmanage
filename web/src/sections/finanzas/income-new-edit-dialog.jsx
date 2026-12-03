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

import { isAccountActive } from 'src/utils/bank-account';

import { getIncome, createIncome, updateIncome } from 'src/actions/incomes';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

import { useClubFinance } from './use-club-finance';
import {
  clubToday,
  incomeToForm,
  incomePayload,
  isEditConflict,
  emptyIncomeForm,
  incomeFormError,
  INCOME_CATEGORIES,
} from './income-logic';

// ----------------------------------------------------------------------
// Nuevo / editar ingreso: fecha, monto, cuenta a la que entró, categoría, detalle y la categoría del club a la que
// corresponde (como los cobros y los egresos; por defecto la categoría en la que está parado el admin). Las reglas
// están en income-logic.js (las mismas de la API).

const toFormValues = (form) => ({ ...form, date: dayjs(form.date).valueOf() });

export function IncomeNewEditDialog({ open, onClose, currentIncome, bankAccounts }) {
  const { t } = useTranslation();
  const { categories, selectedWorkspaceId } = useClubFinance();
  const today = clubToday();
  // Una llave por formulario abierto (igual que el pago de un egreso).
  const [idempotencyKey] = useState(() => crypto.randomUUID());
  // La versión que se editó; tras un 409 pasa a ser la del ingreso recargado.
  const [version, setVersion] = useState(currentIncome?.version);

  const initial = currentIncome
    ? incomeToForm(currentIncome)
    : { ...emptyIncomeForm(today), workspaceId: selectedWorkspaceId };
  const methods = useForm({ defaultValues: toFormValues(initial) });

  const {
    reset,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  // Al editar se muestra también la cuenta actual aunque esté inactiva (la API solo la exige al cambiarla).
  const accountOptions = bankAccounts.filter(
    (account) => isAccountActive(account) || account.id === currentIncome?.bank_account_id
  );

  // Otro admin lo cambió mientras este formulario estaba abierto: se recarga con los datos actuales y su versión,
  // el formulario sigue abierto para revisar y guardar de nuevo.
  const reloadAfterConflict = async () => {
    try {
      const fresh = await getIncome(currentIncome.id);
      if (fresh.voided) {
        toast.warning(t('label_income_conflict_voided'));
        onClose();
        return;
      }
      setVersion(fresh.version);
      reset(toFormValues(incomeToForm(fresh)));
      toast.warning(t('label_income_conflict_reloaded'));
    } catch (error) {
      toast.error(error?.message || t('label_income_error_save'));
    }
  };

  const onSubmit = handleSubmit(async (data) => {
    const form = { ...data, date: data.date ? dayjs(data.date).format('YYYY-MM-DD') : '' };
    const problem = incomeFormError(form, today);
    if (problem) {
      toast.error(t(problem));
      return;
    }
    try {
      if (currentIncome) {
        await updateIncome(currentIncome.id, { ...incomePayload(form), expected_version: version });
      } else {
        // La misma llave en cada reintento de este formulario: la API no guarda el ingreso dos veces.
        await createIncome({ ...incomePayload(form), idempotency_key: idempotencyKey });
      }
      toast.success(t(currentIncome ? 'update_success' : 'create_success'));
      onClose();
    } catch (error) {
      if (currentIncome && isEditConflict(error)) {
        await reloadAfterConflict();
        return;
      }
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
              maxDate={dayjs(today).add(1, 'day')}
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
