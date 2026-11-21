import dayjs from 'dayjs';
import { useState } from 'react';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fCurrency } from 'src/utils/format-number';

import { createFinanceTournament } from 'src/actions/finance-tournaments';

import { toast } from 'src/components/snackbar';
import { NumberField } from 'src/components/number-input';

import { useClubFinance } from './use-club-finance';
import { tournamentFormError, newTournamentPayload } from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Fecha opcional (YYYY-MM-DD o ''), con botón para borrarla.

export function OptionalDateField({ label, value, onChange, minDate }) {
  return (
    <MobileDatePicker
      label={label}
      value={value ? dayjs(value) : null}
      minDate={minDate ? dayjs(minDate) : undefined}
      onChange={(next) => onChange(next && next.isValid() ? next.format('YYYY-MM-DD') : '')}
      format="DD/MM/YYYY"
      slotProps={{
        textField: { fullWidth: true, size: 'small' },
        actionBar: { actions: ['clear', 'cancel', 'accept'] },
      }}
    />
  );
}

// ----------------------------------------------------------------------
// "Nuevo torneo": lo mínimo para presupuestarlo. Los costos se agregan en el detalle.

export function FinanceTournamentNewDialog({ open, onClose }) {
  const router = useRouter();
  const { categories } = useClubFinance();
  const [form, setForm] = useState({
    name: '',
    workspaceId: '',
    startDate: '',
    endDate: '',
    expectedPlayers: 0,
    pricePerPlayer: 0,
  });
  const [submitting, setSubmitting] = useState(false);

  const set = (key) => (value) => setForm((prev) => ({ ...prev, [key]: value }));
  const expectedIncome = (Number(form.expectedPlayers) || 0) * (Number(form.pricePerPlayer) || 0);

  const handleSubmit = async () => {
    const problem = tournamentFormError(form);
    if (problem) {
      toast.error(problem);
      return;
    }
    try {
      setSubmitting(true);
      const created = await createFinanceTournament(newTournamentPayload(form));
      toast.success('Torneo creado. Ahora agrega sus costos.');
      onClose();
      router.push(paths.dashboard.finanzas.tournament(created.id));
    } catch (error) {
      toast.error(error.message || 'No se pudo crear el torneo');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Nuevo torneo</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <TextField
            autoFocus
            size="small"
            label="Nombre"
            placeholder="Ej. Copa Lichi 2026"
            value={form.name}
            onChange={(event) => set('name')(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />
          <TextField
            select
            size="small"
            label="Categoría (opcional)"
            value={form.workspaceId}
            onChange={(event) => set('workspaceId')(event.target.value)}
            helperText="Solo una etiqueta; se usa por defecto al generar los cobros"
          >
            <MenuItem value="">Sin categoría</MenuItem>
            {categories.map((category) => (
              <MenuItem key={category.id} value={category.id}>
                {category.name}
              </MenuItem>
            ))}
          </TextField>
          <OptionalDateField
            label="Inicio (opcional)"
            value={form.startDate}
            onChange={set('startDate')}
          />
          <OptionalDateField
            label="Fin (opcional)"
            value={form.endDate}
            onChange={set('endDate')}
            minDate={form.startDate}
          />
          <NumberField
            size="small"
            label="Jugadores esperados"
            value={form.expectedPlayers}
            onChange={(value) => set('expectedPlayers')(Math.trunc(value))}
          />
          <NumberField
            size="small"
            label="Precio por jugador"
            value={form.pricePerPlayer}
            onChange={set('pricePerPlayer')}
            helperText={`Ingreso esperado: ${fCurrency(expectedIncome) || '$0'}. Puede ser 0 si el club paga todo.`}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          Cancelar
        </Button>
        <LoadingButton variant="contained" loading={submitting} onClick={handleSubmit}>
          Crear torneo
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
