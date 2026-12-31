import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { toast } from 'src/components/snackbar';

import { OptionalDateField } from './finance-tournament-new-dialog';
import { translateMessage, tournamentFormError } from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Datos de un torneo que no son plata: nombre, categoría, fechas y notas.

export function FinanceTournamentDataDialog({ draft, categories, onClose, onSave }) {
  const { t } = useTranslation();
  const [form, setForm] = useState({
    name: draft.name,
    workspaceId: draft.workspaceId,
    startDate: draft.startDate,
    endDate: draft.endDate,
    notes: draft.notes,
  });
  const set = (key) => (value) => setForm((prev) => ({ ...prev, [key]: value }));

  const handleSave = () => {
    const problem = tournamentFormError({ ...draft, ...form });
    if (problem) toast.error(translateMessage(t, problem));
    else onSave(form);
  };

  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>{t('label_finance_tournament_data')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <TextField
            autoFocus
            size="small"
            label={t('label_finance_tournament_name')}
            value={form.name}
            onChange={(event) => set('name')(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />
          <TextField
            select
            size="small"
            label={t('label_finance_tournament_category_optional')}
            value={form.workspaceId}
            onChange={(event) => set('workspaceId')(event.target.value)}
          >
            <MenuItem value="">{t('label_finance_tournament_no_category')}</MenuItem>
            {categories.map((category) => (
              <MenuItem key={category.id} value={category.id}>
                {category.name}
              </MenuItem>
            ))}
          </TextField>
          <OptionalDateField
            label={t('label_finance_tournament_start_optional')}
            value={form.startDate}
            onChange={set('startDate')}
          />
          <OptionalDateField
            label={t('label_finance_tournament_end_optional')}
            value={form.endDate}
            onChange={set('endDate')}
            minDate={form.startDate}
          />
          <TextField
            multiline
            size="small"
            label={t('label_finance_tournament_notes_optional')}
            value={form.notes}
            onChange={(event) => set('notes')(event.target.value)}
            inputProps={{ maxLength: 280 }}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          {t('label_finance_tournament_cancel')}
        </Button>
        <Button variant="contained" onClick={handleSave}>
          {t('label_finance_tournament_done')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
