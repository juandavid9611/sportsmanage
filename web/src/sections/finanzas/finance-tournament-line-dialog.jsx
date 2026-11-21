import { useState } from 'react';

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
      toast.error(problem);
      return;
    }
    onSave(next);
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>{line ? 'Editar costo' : 'Agregar costo'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <TextField
            autoFocus
            label="Nombre"
            placeholder="Ej. Inscripción, DT, arbitraje"
            value={name}
            onChange={(event) => setName(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />
          <TextField
            select
            label="Categoría de gasto"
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
            label={perPlayer ? 'Monto por jugador' : 'Monto'}
            value={amount}
            onChange={setAmount}
            helperText={
              perPlayer
                ? `× ${players} jugadores esperados = ${fCurrency(lineExpectedTotal({ amount, per_player: true }, players)) || '$0'}`
                : 'Costo total, sin importar cuántos jugadores haya'
            }
          />
          <FormControlLabel
            control={
              <Switch
                checked={perPlayer}
                onChange={(event) => setPerPlayer(event.target.checked)}
              />
            }
            label="Por jugador (se multiplica por los jugadores esperados)"
          />
          <TextField
            label="Notas (opcional)"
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
          Cancelar
        </Button>
        <Button variant="contained" onClick={handleSave}>
          {line ? 'Aplicar' : 'Agregar'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
