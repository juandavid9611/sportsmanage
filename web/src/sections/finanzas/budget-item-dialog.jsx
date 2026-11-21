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

import { createBudgetItem, updateBudgetItem } from 'src/actions/budgets';

import { toast } from 'src/components/snackbar';
import { NumberField } from 'src/components/number-input';

import { defaultCategoryId } from './club-finance';
import { useClubFinance } from './use-club-finance';
import { EXPENSE_CATEGORY_OPTIONS } from './expense-categories';

// ----------------------------------------------------------------------
// Alta / edición de un ítem fijo del catálogo (categoría del club, categoría de gasto, nombre, costo
// mensual). El catálogo es del club: la categoría del club es una etiqueta (por defecto la actual).

export function BudgetItemDialog({ open, onClose, item }) {
  const { t } = useTranslation();
  const { categories, categoryNameOf, selectedWorkspaceId } = useClubFinance();
  const [workspaceId, setWorkspaceId] = useState(() =>
    defaultCategoryId({ current: item?.workspace_id, selectedId: selectedWorkspaceId, categories })
  );
  const [category, setCategory] = useState(item?.category || EXPENSE_CATEGORY_OPTIONS[0]);
  const [name, setName] = useState(item?.name || '');
  const [unitCost, setUnitCost] = useState(item?.unit_cost || 0);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async () => {
    if (!name.trim() || !(unitCost > 0) || !workspaceId) {
      toast.error(t('label_budget_item_required'));
      return;
    }
    try {
      setSubmitting(true);
      const data = { category, name: name.trim(), unit_cost: unitCost };
      // Al editar, workspace_id en el cuerpo = moverlo de categoría (si no cambió, no pasa nada).
      if (item) await updateBudgetItem(item.id, { ...data, workspace_id: workspaceId });
      else await createBudgetItem(data, workspaceId);
      toast.success(t(item ? 'update_success' : 'create_success'));
      onClose();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>{t(item ? 'label_budget_item_edit' : 'label_budget_item_add')}</DialogTitle>

      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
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
            {workspaceId && !categories.some((option) => option.id === workspaceId) && (
              <MenuItem value={workspaceId}>{categoryNameOf(workspaceId) || workspaceId}</MenuItem>
            )}
          </TextField>

          <TextField
            select
            label={t('label_expense_category')}
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            {EXPENSE_CATEGORY_OPTIONS.map((option) => (
              <MenuItem key={option} value={option}>
                {option}
              </MenuItem>
            ))}
          </TextField>

          <TextField
            autoFocus
            label={t('label_budget_item_name')}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />

          <NumberField
            label={t('label_budget_item_cost')}
            value={unitCost}
            onChange={setUnitCost}
          />
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          {t('label_close')}
        </Button>
        <LoadingButton variant="contained" loading={submitting} onClick={handleSubmit}>
          {t('label_save')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
