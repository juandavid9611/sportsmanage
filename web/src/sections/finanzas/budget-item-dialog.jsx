import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { updateBudgetItem } from 'src/actions/budgets';

import { toast } from 'src/components/snackbar';

import { categoryLabel } from './budget-labels';
import { INCOME_CATEGORIES } from './income-logic';
import { useClubFinance } from './use-club-finance';
import { EXPENSE_CATEGORY_OPTIONS } from './expense-categories';
import { isIncome, TOURNAMENTS, PLAYER_CHARGES } from './budget-logic';

// ----------------------------------------------------------------------
// Editar un concepto: nombre, categoría y categoría del club (una etiqueta). El precio se cambia en el mes.

export function BudgetItemDialog({ item, onClose }) {
  const { t } = useTranslation();
  const { categories, categoryNameOf } = useClubFinance();
  const [workspaceId, setWorkspaceId] = useState(item.workspace_id);
  const [category, setCategory] = useState(item.category);
  const [name, setName] = useState(item.name);
  const [submitting, setSubmitting] = useState(false);
  const options = isIncome(item)
    ? [PLAYER_CHARGES, ...INCOME_CATEGORIES]
    : // Los torneos tienen su propio presupuesto: con esa categoría el concepto desaparecería de aquí.
      EXPENSE_CATEGORY_OPTIONS.filter((option) => option !== TOURNAMENTS);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setSubmitting(true);
    try {
      // workspace_id en el cuerpo = moverlo de categoría del club (si no cambió, no pasa nada).
      await updateBudgetItem(item.id, {
        category,
        name: name.trim(),
        unit_cost: item.unit_cost,
        workspace_id: workspaceId,
      });
      toast.success(t('update_success'));
      onClose();
    } catch (error) {
      toast.error(error.message);
      setSubmitting(false);
    }
  };

  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <form onSubmit={handleSubmit}>
        <DialogTitle>{t('label_budget_item_edit')}</DialogTitle>

        <DialogContent>
          <Stack spacing={3} sx={{ pt: 1 }}>
            <TextField
              autoFocus
              label={t('label_budget_item_name')}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />

            <TextField
              select
              label={t('label_expense_category')}
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              {options.map((option) => (
                <MenuItem key={option} value={option}>
                  {categoryLabel(t, option)}
                </MenuItem>
              ))}
            </TextField>

            <TextField
              select
              label={t('label_finance_category')}
              helperText={t('label_finance_category_helper')}
              value={workspaceId}
              onChange={(event) => setWorkspaceId(event.target.value)}
            >
              {categories.map((option) => (
                <MenuItem key={option.id} value={option.id}>
                  {option.name}
                </MenuItem>
              ))}
              {!categories.some((option) => option.id === workspaceId) && (
                <MenuItem value={workspaceId}>
                  {categoryNameOf(workspaceId) || workspaceId}
                </MenuItem>
              )}
            </TextField>
          </Stack>
        </DialogContent>

        <DialogActions>
          <Button variant="soft" color="inherit" onClick={onClose}>
            {t('label_close')}
          </Button>
          <LoadingButton
            type="submit"
            variant="contained"
            loading={submitting}
            disabled={!name.trim()}
          >
            {t('label_save')}
          </LoadingButton>
        </DialogActions>
      </form>
    </Dialog>
  );
}
