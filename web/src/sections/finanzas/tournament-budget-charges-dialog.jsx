import dayjs from 'dayjs';
import { useState } from 'react';

import Box from '@mui/material/Box';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Switch from '@mui/material/Switch';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import FormControlLabel from '@mui/material/FormControlLabel';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { createTournamentCharges } from 'src/actions/tournament-budget';

import { toast } from 'src/components/snackbar';
import { NumberField } from 'src/components/number-input';

import {
  chargesPayload,
  chargesFormError,
  chargesResultCounts,
  tournamentChargesHref,
} from './tournament-budget-logic';

// ----------------------------------------------------------------------
// "Generar cobros a la plantilla": un cobro por jugador con usuario, por el precio por jugador.
// La API no duplica: quien ya tiene un cobro del torneo (no cancelado) queda en "ya tenían".

export function TournamentChargesDialog({
  open,
  tournament,
  price,
  playersWithUser,
  guests,
  onClose,
}) {
  const [dueDate, setDueDate] = useState(dayjs().add(15, 'day').format('YYYY-MM-DD'));
  const [allowInstallments, setAllowInstallments] = useState(false);
  const [maxInstallments, setMaxInstallments] = useState(2);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);

  const handleSubmit = async () => {
    const form = { dueDate, allowInstallments, maxInstallments };
    const problem = chargesFormError(form);
    if (problem) {
      toast.error(problem);
      return;
    }
    try {
      setSubmitting(true);
      setResult(await createTournamentCharges(tournament.id, chargesPayload(form)));
    } catch (error) {
      toast.error(error.message || 'No se pudieron generar los cobros');
    } finally {
      setSubmitting(false);
    }
  };

  const counts = chargesResultCounts(result);

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Generar cobros a la plantilla</DialogTitle>

      {!result ? (
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Alert severity="info">
              Se crea un cobro de <strong>{fCurrency(price)}</strong> &quot;Torneo {tournament.name}
              &quot; para cada jugador de la plantilla con usuario ({playersWithUser}). A quien ya
              tenga un cobro de este torneo no se le crea otro.
              {guests > 0 && ` Los ${guests} invitados sin usuario no reciben cobro.`}
            </Alert>
            <MobileDatePicker
              label="Vence el"
              value={dayjs(dueDate)}
              onChange={(value) =>
                value && value.isValid() && setDueDate(value.format('YYYY-MM-DD'))
              }
              format="DD/MM/YYYY"
              slotProps={{ textField: { fullWidth: true } }}
            />
            <FormControlLabel
              control={
                <Switch
                  checked={allowInstallments}
                  onChange={(event) => setAllowInstallments(event.target.checked)}
                />
              }
              label="Permitir pagar en cuotas"
            />
            {allowInstallments && (
              <NumberField
                label="Máximo de cuotas"
                value={maxInstallments}
                onChange={setMaxInstallments}
                helperText="Entre 2 y 100"
              />
            )}
          </Stack>
        </DialogContent>
      ) : (
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <ResultRow label="Cobros creados" value={counts.created} color="success.main" />
            <ResultRow label="Ya tenían cobro del torneo" value={counts.alreadyCharged} />
            <ResultRow label="Sin usuario (invitados)" value={counts.noUser} />
            {counts.userNotFound > 0 && (
              <ResultRow label="Usuario no encontrado" value={counts.userNotFound} />
            )}
            {counts.errors > 0 && (
              <Alert severity="error">
                {counts.errors} no se pudieron crear:{' '}
                {result.errors.map((row) => row.name || row.user_id).join(', ')}. Volvé a
                intentarlo: los ya creados no se duplican.
              </Alert>
            )}
          </Stack>
        </DialogContent>
      )}

      <DialogActions>
        {!result ? (
          <>
            <Button variant="soft" color="inherit" onClick={onClose}>
              Cancelar
            </Button>
            <LoadingButton variant="contained" loading={submitting} onClick={handleSubmit}>
              Generar cobros
            </LoadingButton>
          </>
        ) : (
          <>
            <Button
              variant="soft"
              component={RouterLink}
              href={tournamentChargesHref(paths.dashboard.admin.invoice.root, tournament.name)}
            >
              Ver cobros
            </Button>
            <Button variant="contained" onClick={onClose}>
              Listo
            </Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}

function ResultRow({ label, value, color = 'text.primary' }) {
  return (
    <Stack direction="row" justifyContent="space-between" alignItems="baseline">
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Box component="span" sx={{ typography: 'h6', color }}>
        {value}
      </Box>
    </Stack>
  );
}
