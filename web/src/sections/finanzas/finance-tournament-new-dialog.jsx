import dayjs from 'dayjs';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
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
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';

import {
  newOtherCost,
  otherCostsTotal,
  removeOtherCost,
  updateOtherCost,
  quickBudgetError,
  translateMessage,
  quickBudgetSummary,
  newTournamentPayload,
  MAX_TOURNAMENT_LINES,
} from './finance-tournament-logic';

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
// "Nuevo torneo" = presupuesto previo: nombre, fecha de inicio, costo del torneo (inscripción), DT,
// otros costos desglosados (descripción + monto, cada uno queda como su propia línea) y jugadores
// esperados. Muestra en vivo el costo total y el precio de equilibrio; el
// precio por jugador arranca en ese valor hasta que el admin lo cambia. Cada costo queda como una
// línea fija del torneo (en el detalle se editan, se agregan más y se cambian categoría y fin).

export function FinanceTournamentNewDialog({ open, onClose }) {
  const { t } = useTranslation();
  const router = useRouter();
  const [form, setForm] = useState({
    name: '',
    startDate: '',
    tournamentCost: 0,
    coachCost: 0,
    otherCosts: [newOtherCost()],
    expectedPlayers: 0,
    pricePerPlayer: 0,
  });
  const [priceTouched, setPriceTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const set = (key) => (value) => setForm((prev) => ({ ...prev, [key]: value }));
  const setOtherCosts = (otherCosts) => setForm((prev) => ({ ...prev, otherCosts }));
  const breakEven = quickBudgetSummary(form).breakEvenPrice;
  // Hasta que el admin escriba un precio, se propone el de equilibrio.
  const price = priceTouched ? form.pricePerPlayer : breakEven || 0;
  const values = { ...form, pricePerPlayer: price };
  const summary = quickBudgetSummary(values);

  const handleSubmit = async () => {
    const problem = quickBudgetError(values);
    if (problem) {
      toast.error(translateMessage(t, problem));
      return;
    }
    try {
      setSubmitting(true);
      const created = await createFinanceTournament(newTournamentPayload(values));
      toast.success(t('label_finance_tournament_created'));
      onClose();
      router.push(paths.dashboard.finanzas.tournament(created.id));
    } catch (error) {
      toast.error(error.message || t('label_finance_tournament_err_create'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>{t('label_finance_tournament_new')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <TextField
            autoFocus
            size="small"
            label={t('label_finance_tournament_tournament_name')}
            placeholder={t('label_finance_tournament_name_placeholder')}
            value={form.name}
            onChange={(event) => set('name')(event.target.value)}
            inputProps={{ maxLength: 120 }}
          />
          <OptionalDateField
            label={t('label_finance_tournament_start_date_optional')}
            value={form.startDate}
            onChange={set('startDate')}
          />
          <NumberField
            size="small"
            label={t('label_finance_tournament_cost_tournament')}
            value={form.tournamentCost}
            onChange={set('tournamentCost')}
          />
          <NumberField
            size="small"
            label={t('label_finance_tournament_cost_coach')}
            value={form.coachCost}
            onChange={set('coachCost')}
          />
          <Stack spacing={1.5}>
            <Stack direction="row" justifyContent="space-between" alignItems="baseline">
              <Typography variant="subtitle2">{t('label_finance_tournament_other_costs')}</Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('label_finance_tournament_total_amount', { amount: fCurrency(otherCostsTotal(form.otherCosts)) || '$0' })}
              </Typography>
            </Stack>
            {form.otherCosts.map((row, index) => (
              <Stack key={row.id} direction="row" spacing={1} alignItems="flex-start">
                <Stack spacing={1} sx={{ flex: 1, minWidth: 0 }}>
                  <TextField
                    size="small"
                    label={t('label_finance_tournament_description_n', { index: index + 1 })}
                    placeholder={t('label_finance_tournament_description_placeholder')}
                    value={row.description}
                    onChange={(event) =>
                      setOtherCosts(
                        updateOtherCost(form.otherCosts, row.id, {
                          description: event.target.value,
                        })
                      )
                    }
                    inputProps={{ maxLength: 120 }}
                  />
                  <NumberField
                    size="small"
                    label={t('label_finance_tournament_amount')}
                    value={row.amount}
                    onChange={(value) =>
                      setOtherCosts(updateOtherCost(form.otherCosts, row.id, { amount: value }))
                    }
                  />
                </Stack>
                <Tooltip title={t('label_finance_tournament_remove')}>
                  <IconButton
                    size="small"
                    onClick={() => setOtherCosts(removeOtherCost(form.otherCosts, row.id))}
                    sx={{ mt: 0.5, '&:hover': { color: 'error.main' } }}
                  >
                    <Iconify icon="solar:trash-bin-trash-bold" width={18} />
                  </IconButton>
                </Tooltip>
              </Stack>
            ))}
            <Box>
              <Button
                size="small"
                variant="soft"
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() => setOtherCosts([...form.otherCosts, newOtherCost()])}
                disabled={form.otherCosts.length >= MAX_TOURNAMENT_LINES - 2}
              >
                {t('label_finance_tournament_add_other_cost')}
              </Button>
            </Box>
          </Stack>
          <NumberField
            size="small"
            label={t('label_finance_tournament_expected_players')}
            value={form.expectedPlayers}
            onChange={(value) => set('expectedPlayers')(Math.trunc(value))}
          />

          <Box
            sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}
          >
            <Stack spacing={1}>
              <SummaryRow label={t('label_finance_tournament_total_cost')} value={fCurrency(summary.costs) || '$0'} />
              <SummaryRow
                label={t('label_finance_tournament_break_even')}
                value={breakEven === null ? '—' : fCurrency(breakEven) || '$0'}
                hint={breakEven === null ? t('label_finance_tournament_break_even_hint_players') : ''}
              />
            </Stack>
          </Box>

          <Divider sx={{ borderStyle: 'dashed' }} />

          <NumberField
            size="small"
            label={t('label_finance_tournament_price_per_player')}
            value={price}
            onChange={(value) => {
              setPriceTouched(true);
              set('pricePerPlayer')(value);
            }}
            helperText={
              priceTouched
                ? t('label_finance_tournament_price_helper_touched', {
                    income: fCurrency(summary.income) || '$0',
                    profit: fCurrency(summary.profit) || '$0',
                  })
                : t('label_finance_tournament_price_helper_proposed')
            }
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          {t('label_finance_tournament_cancel')}
        </Button>
        <LoadingButton variant="contained" loading={submitting} onClick={handleSubmit}>
          {t('label_finance_tournament_create')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}

function SummaryRow({ label, value, hint }) {
  return (
    <Box>
      <Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={2}>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {label}
        </Typography>
        <Typography variant="subtitle1" sx={{ whiteSpace: 'nowrap' }}>
          {value}
        </Typography>
      </Stack>
      {hint && (
        <Typography variant="caption" sx={{ color: 'text.disabled' }}>
          {hint}
        </Typography>
      )}
    </Box>
  );
}
