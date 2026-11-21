import dayjs from 'dayjs';
import { useMemo, useState } from 'react';
import { Trans, useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import List from '@mui/material/List';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Switch from '@mui/material/Switch';
import Divider from '@mui/material/Divider';
import Checkbox from '@mui/material/Checkbox';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import ListItemText from '@mui/material/ListItemText';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import InputAdornment from '@mui/material/InputAdornment';
import ListItemButton from '@mui/material/ListItemButton';
import LinearProgress from '@mui/material/LinearProgress';
import FormControlLabel from '@mui/material/FormControlLabel';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';

import { fCurrency } from 'src/utils/format-number';

import { useGetUsers } from 'src/actions/user';
import {
  useGetFinanceTournamentCharges,
  createFinanceTournamentCharges,
} from 'src/actions/finance-tournaments';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';

import { useClubFinance } from './use-club-finance';
import {
  playerOptions,
  chargedUserIds,
  chargesPayload,
  toggleSelected,
  translateMessage,
  chargesFormError,
  selectionSummary,
  toggleAllVisible,
  chargesResultCounts,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// "Generar cobros": el admin elige jugadores entre los usuarios del club (filtrables por
// categoría) y se crea un cobro por jugador por el precio por jugador. La API no duplica: quien
// ya tiene un cobro del torneo (no cancelado) aparece marcado y no se puede volver a elegir.

export function FinanceTournamentChargesDialog({ open, tournament, onClose, onShowCharges }) {
  const { t } = useTranslation();
  const { categories, categoryNameOf, selectedWorkspaceId } = useClubFinance();
  const { users, usersLoading } = useGetUsers(null, false, true);
  const { charges, chargesLoading } = useGetFinanceTournamentCharges(tournament.id);

  const [workspaceId, setWorkspaceId] = useState(
    tournament.workspace_id || selectedWorkspaceId || ''
  );
  const [dueDate, setDueDate] = useState(dayjs().add(15, 'day').format('YYYY-MM-DD'));
  const [allowInstallments, setAllowInstallments] = useState(false);
  const [maxInstallments, setMaxInstallments] = useState(2);
  const [filterWorkspace, setFilterWorkspace] = useState(tournament.workspace_id || '');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(() => new Set());
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);

  const charged = useMemo(() => chargedUserIds(charges), [charges]);
  const visible = useMemo(
    () => playerOptions(users, { workspaceId: filterWorkspace, query }),
    [users, filterWorkspace, query]
  );
  const counts = selectionSummary({
    selected: selected.size,
    alreadyCharged: charged.size,
    expected: tournament.expected_players,
  });
  const price = Number(tournament.price_per_player) || 0;

  const handleSubmit = async () => {
    const form = { userIds: selected, dueDate, allowInstallments, maxInstallments, workspaceId };
    const problem = chargesFormError(form);
    if (problem) {
      toast.error(translateMessage(t, problem));
      return;
    }
    try {
      setSubmitting(true);
      setResult(await createFinanceTournamentCharges(tournament.id, chargesPayload(form)));
    } catch (error) {
      toast.error(error.message || t('label_finance_tournament_charges_create_error'));
    } finally {
      setSubmitting(false);
    }
  };

  const resultCounts = chargesResultCounts(result);
  const membershipsLabel = (user) =>
    (user.memberships || [])
      .map((m) => categoryNameOf(m.workspace_id))
      .filter(Boolean)
      .join(' · ');

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{t('label_finance_tournament_charges_title')}</DialogTitle>

      {!result ? (
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Alert severity="info">
              <Trans
                i18nKey="label_finance_tournament_charges_info"
                values={{
                  price: fCurrency(price),
                  name: tournament.name,
                  interpolation: { escapeValue: false },
                }}
                components={{ strong: <strong /> }}
              />
            </Alert>

            <TextField
              select
              size="small"
              label={t('label_finance_tournament_charges_workspace')}
              value={workspaceId}
              onChange={(event) => setWorkspaceId(event.target.value)}
              helperText={t('label_finance_tournament_charges_workspace_helper')}
            >
              {categories.map((category) => (
                <MenuItem key={category.id} value={category.id}>
                  {category.name}
                </MenuItem>
              ))}
            </TextField>

            <MobileDatePicker
              label={t('label_finance_tournament_charges_due_on')}
              value={dayjs(dueDate)}
              onChange={(value) =>
                value && value.isValid() && setDueDate(value.format('YYYY-MM-DD'))
              }
              format="DD/MM/YYYY"
              slotProps={{ textField: { fullWidth: true, size: 'small' } }}
            />

            <Stack spacing={1.5}>
              <FormControlLabel
                control={
                  <Switch
                    checked={allowInstallments}
                    onChange={(event) => setAllowInstallments(event.target.checked)}
                  />
                }
                label={t('label_finance_tournament_charges_allow_installments')}
              />
              {allowInstallments && (
                <NumberField
                  size="small"
                  label={t('label_finance_tournament_charges_max_installments')}
                  value={maxInstallments}
                  onChange={setMaxInstallments}
                  helperText={t('label_finance_tournament_charges_max_installments_helper')}
                />
              )}
            </Stack>

            <Divider />

            <Stack spacing={1.5}>
              <Stack
                direction={{ xs: 'column', sm: 'row' }}
                justifyContent="space-between"
                alignItems={{ xs: 'flex-start', sm: 'center' }}
                spacing={1}
              >
                <Typography variant="subtitle2">{t('label_finance_tournament_players')}</Typography>
                <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
                  <Label color="primary">{t('label_finance_tournament_selected_count', { count: selected.size })}</Label>
                  {charged.size > 0 && <Label color="default">{t('label_finance_tournament_already_charged_count', { count: charged.size })}</Label>}
                  <Label color={counts.over ? 'warning' : 'default'}>
                    {t('label_finance_tournament_total_of_expected', { total: counts.total, expected: counts.expected })}
                  </Label>
                </Stack>
              </Stack>

              {counts.over && (
                <Alert severity="warning" sx={{ py: 0 }}>
                  {t('label_finance_tournament_over_expected', { expected: counts.expected })}
                </Alert>
              )}

              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
                <TextField
                  select
                  size="small"
                  label={t('label_finance_tournament_category')}
                  value={filterWorkspace}
                  onChange={(event) => setFilterWorkspace(event.target.value)}
                  sx={{ minWidth: { sm: 180 } }}
                >
                  <MenuItem value="">{t('label_finance_tournament_all')}</MenuItem>
                  {categories.map((category) => (
                    <MenuItem key={category.id} value={category.id}>
                      {category.name}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField
                  size="small"
                  fullWidth
                  placeholder={t('label_finance_tournament_search_placeholder')}
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <Iconify icon="eva:search-fill" sx={{ color: 'text.disabled' }} />
                      </InputAdornment>
                    ),
                  }}
                />
              </Stack>

              <Box>
                <Button
                  size="small"
                  variant="soft"
                  disabled={!visible.length}
                  onClick={() =>
                    setSelected((prev) =>
                      toggleAllVisible(
                        prev,
                        visible.map((user) => user.id),
                        charged
                      )
                    )
                  }
                >
                  {t('label_finance_tournament_toggle_visible', { count: visible.length })}
                </Button>
              </Box>

              <Box
                sx={{
                  maxHeight: 320,
                  overflowY: 'auto',
                  borderRadius: 1,
                  border: (theme) => `1px solid ${theme.palette.divider}`,
                }}
              >
                {usersLoading || chargesLoading ? (
                  <Box sx={{ p: 3 }}>
                    <LinearProgress />
                  </Box>
                ) : visible.length === 0 ? (
                  <Typography
                    variant="body2"
                    sx={{ p: 3, textAlign: 'center', color: 'text.secondary' }}
                  >
                    {t('label_finance_tournament_no_users')}
                  </Typography>
                ) : (
                  <List dense disablePadding>
                    {visible.map((user) => {
                      const already = charged.has(user.id);
                      return (
                        <ListItemButton
                          key={user.id}
                          disabled={already}
                          onClick={() => setSelected((prev) => toggleSelected(prev, user.id))}
                        >
                          <Checkbox
                            edge="start"
                            size="small"
                            checked={already || selected.has(user.id)}
                            tabIndex={-1}
                            disableRipple
                          />
                          <ListItemText
                            primary={user.name || user.email}
                            secondary={membershipsLabel(user) || user.email}
                            primaryTypographyProps={{ noWrap: true }}
                            secondaryTypographyProps={{ noWrap: true }}
                          />
                          {already && (
                            <Label color="success" sx={{ ml: 1, flexShrink: 0 }}>
                              {t('label_finance_tournament_has_charge')}
                            </Label>
                          )}
                        </ListItemButton>
                      );
                    })}
                  </List>
                )}
              </Box>
            </Stack>
          </Stack>
        </DialogContent>
      ) : (
        <DialogContent>
          <Stack spacing={1.5} sx={{ pt: 1 }}>
            <ResultRow label={t('label_finance_tournament_result_created')} value={resultCounts.created} color="success.main" />
            <ResultRow label={t('label_finance_tournament_result_already')} value={resultCounts.alreadyCharged} />
            {resultCounts.notMember > 0 && (
              <ResultRow label={t('label_finance_tournament_result_not_member')} value={resultCounts.notMember} />
            )}
            {resultCounts.userNotFound > 0 && (
              <ResultRow label={t('label_finance_tournament_result_user_not_found')} value={resultCounts.userNotFound} />
            )}
            {resultCounts.errors > 0 && (
              <Alert severity="error">
                {t('label_finance_tournament_result_errors', {
                  count: resultCounts.errors,
                  names: result.errors.map((row) => row.name || row.user_id).join(', '),
                  interpolation: { escapeValue: false },
                })}
              </Alert>
            )}
          </Stack>
        </DialogContent>
      )}

      <DialogActions>
        {!result ? (
          <>
            <Button variant="soft" color="inherit" onClick={onClose}>
              {t('label_finance_tournament_cancel')}
            </Button>
            <LoadingButton
              variant="contained"
              loading={submitting}
              disabled={!selected.size}
              onClick={handleSubmit}
            >
              {selected.size
                ? t(
                    selected.size === 1
                      ? 'label_finance_tournament_generate_one_charge'
                      : 'label_finance_tournament_generate_n_charges',
                    { count: selected.size }
                  )
                : t('label_finance_tournament_generate_charges')}
            </LoadingButton>
          </>
        ) : (
          <>
            <Button variant="soft" onClick={onShowCharges}>
              {t('label_finance_tournament_view_charges')}
            </Button>
            <Button variant="contained" onClick={onClose}>
              {t('label_finance_tournament_done')}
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
