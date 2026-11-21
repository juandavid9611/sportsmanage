import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Switch from '@mui/material/Switch';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import FormControlLabel from '@mui/material/FormControlLabel';

import { fCurrency } from 'src/utils/format-number';

import { toast } from 'src/components/snackbar';
import { NumberField } from 'src/components/number-input';

import { EXPENSE_CATEGORY_OPTIONS } from 'src/sections/finanzas/expense-categories';

import { lineError, newLocalLineId, lineExpectedTotal } from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Alta / edición de una línea de costo de un torneo de Finanzas. Solo cambia el borrador: se guarda
// con "Guardar cambios".

export function FinanceTournamentLineDialog({ open, line, players, onClose, onSave }) {
  const { t } = useTranslation();
  const [name, setName] = useState(line?.name || '');
  const [category, setCategory] = useState(line?.category || 'Torneos');
  const [amount, setAmount] = useState(line?.amount || 0);
  const [perPlayer, setPerPlayer] = useState(!!line?.per_player);
  const [notes, setNotes] = useState(line?.notes || '');

  const handleSave = () => {
    const next = {
      id: line?.id || newLocalLineId(),
      name: name.trim(),
      category,
      amount,
      per_player: perPlayer,
      notes: notes.trim(),
    };
    const problem = lineError(next, EXPENSE_CATEGORY_OPTIONS);
    if (problem) {
      toast.error(t(problem));
      return;
    }
    onSave(next);
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>{line ? t('label_finance_tournament_edit_cost') : t('label_finance_tournament_add_cost')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <TextField
            autoFocus
            label={t('label_finance_tournament_name')}
            placeholder={t('label_finance_tournament_line_name_placeholder')}
            value={name}
            onChange={(event) => setName(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />
          <TextField
            select
            label={t('label_finance_tournament_expense_category')}
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            {EXPENSE_CATEGORY_OPTIONS.map((option) => (
              <MenuItem key={option} value={option}>
                {option}
              </MenuItem>
            ))}
          </TextField>
          <NumberField
            label={
              perPlayer
                ? t('label_finance_tournament_amount_per_player')
                : t('label_finance_tournament_amount')
            }
            value={amount}
            onChange={setAmount}
            helperText={
              perPlayer
                ? t('label_finance_tournament_per_player_helper', {
                    players,
                    total:
                      fCurrency(lineExpectedTotal({ amount, per_player: true }, players)) || '$0',
                  })
                : t('label_finance_tournament_total_cost_helper')
            }
          />
          <FormControlLabel
            control={
              <Switch
                checked={perPlayer}
                onChange={(event) => setPerPlayer(event.target.checked)}
              />
            }
            label={t('label_finance_tournament_per_player_switch')}
          />
          <TextField
            label={t('label_finance_tournament_notes_optional')}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            multiline
            minRows={2}
            inputProps={{ maxLength: 280 }}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          {t('label_finance_tournament_cancel')}
        </Button>
        <Button variant="contained" onClick={handleSave}>
          {line ? t('label_finance_tournament_apply') : t('label_finance_tournament_add')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
