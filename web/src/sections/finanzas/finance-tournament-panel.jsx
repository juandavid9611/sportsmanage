import { useTranslation } from 'react-i18next';
import { useMemo, useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Menu from '@mui/material/Menu';
import Table from '@mui/material/Table';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TableRow from '@mui/material/TableRow';
import Grid from '@mui/material/Unstable_Grid2';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import TableContainer from '@mui/material/TableContainer';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import {
  deleteFinanceTournament,
  updateFinanceTournament,
  useGetFinanceTournamentSummary,
} from 'src/actions/finance-tournaments';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';
import { ConfirmDialog } from 'src/components/custom-dialog';

import { useClubFinance } from './use-club-finance';
import { OptionalDateField } from './finance-tournament-new-dialog';
import { FinanceTournamentLineDialog } from './finance-tournament-line-dialog';
import { FinanceTournamentChargesDialog } from './finance-tournament-charges-dialog';
import { FinanceTournamentChargesListDialog } from './finance-tournament-charges-list-dialog';
import {
  percentOf,
  removeLine,
  upsertLine,
  profitColor,
  spentByLine,
  isDraftDirty,
  isLocalLineId,
  statusPayload,
  canOfferDelete,
  draftToPayload,
  computeExpected,
  translateMessage,
  tournamentToDraft,
  tournamentFormError,
  MAX_TOURNAMENT_LINES,
  tournamentExpenseHref,
  tournamentStatusOption,
  TOURNAMENT_STATUS_OPTIONS,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Detalle de un torneo de Finanzas (solo admins de finanzas del club). El admin edita un borrador
// (datos del torneo + líneas de costo) y lo guarda de una vez; el "Esperado" se recalcula en vivo
// con los jugadores esperados. El "Real" viene del resumen de la API: lo cobrado (cobros del
// torneo) y los egresos ligados al torneo / a cada línea.

const outlined = { boxShadow: 'none', border: (t) => `1px solid ${t.palette.divider}` };

export function FinanceTournamentPanel({ tournament }) {
  const { t } = useTranslation();
  const router = useRouter();
  const tournamentId = tournament.id;
  const { categories, categoryNameOf } = useClubFinance();
  const { summary, summaryError } = useGetFinanceTournamentSummary(tournamentId);

  // `base` = la versión guardada de la que salió el borrador. Si otro admin guarda (o SWR trae una
  // revisión nueva) y no hay cambios locales, el borrador se rehace; si los hay, se avisa.
  const [base, setBase] = useState(tournament);
  const [draft, setDraft] = useState(() => tournamentToDraft(tournament));
  const [saving, setSaving] = useState(false);
  const [lineDialog, setLineDialog] = useState({ open: false, line: null });
  const [chargesOpen, setChargesOpen] = useState(false);
  const [chargesListOpen, setChargesListOpen] = useState(false);
  const [statusAnchor, setStatusAnchor] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const dirty = isDraftDirty(draft, base);
  const stale = tournament.revision !== base.revision;

  useEffect(() => {
    if (tournament.revision === base.revision || dirty) return;
    setBase(tournament);
    setDraft(tournamentToDraft(tournament));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tournament.revision]);

  const players = Number(draft.expectedPlayers) || 0;
  const expected = useMemo(
    () => computeExpected({ pricePerPlayer: draft.pricePerPlayer, lines: draft.lines, players }),
    [draft, players]
  );
  const spent = useMemo(() => spentByLine(summary), [summary]);
  const status = tournamentStatusOption(tournament.status);
  const closed = tournament.status === 'cerrado';
  const price = Number(tournament.price_per_player) || 0;
  const canCharge = !dirty && !closed && price > 0;
  const real = summary?.real;

  const setField = (key) => (value) => setDraft((prev) => ({ ...prev, [key]: value }));

  const handleSave = async () => {
    const problem = tournamentFormError(draft);
    if (problem) {
      toast.error(translateMessage(t, problem));
      return;
    }
    try {
      setSaving(true);
      const saved = await updateFinanceTournament(tournamentId, draftToPayload(draft));
      setBase(saved);
      setDraft(tournamentToDraft(saved));
      toast.success(t('label_finance_tournament_saved'));
    } catch (error) {
      toast.error(
        error.status === 409
          ? t('label_finance_tournament_err_save_conflict')
          : error.message || t('label_finance_tournament_err_save')
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDiscard = () => {
    setBase(tournament);
    setDraft(tournamentToDraft(tournament));
  };

  const handleStatus = async (value) => {
    setStatusAnchor(null);
    if (value === tournament.status) return;
    try {
      await updateFinanceTournament(tournamentId, statusPayload(tournament, value));
      toast.success(
        t('label_finance_tournament_status_changed', {
          status: t(tournamentStatusOption(value).labelKey).toLowerCase(),
        })
      );
    } catch (error) {
      toast.error(
        error.status === 409
          ? t('label_finance_tournament_err_status_conflict')
          : error.message || t('label_finance_tournament_err_status')
      );
    }
  };

  const handleDelete = async () => {
    try {
      setDeleting(true);
      await deleteFinanceTournament(tournamentId);
      toast.success(t('label_finance_tournament_deleted'));
      router.push(paths.dashboard.finanzas.tournaments);
    } catch (error) {
      toast.error(
        error.status === 409
          ? t('label_finance_tournament_err_delete_conflict')
          : error.message || t('label_finance_tournament_err_delete')
      );
      setConfirmDelete(false);
    } finally {
      setDeleting(false);
    }
  };

  const subtitle = [
    categoryNameOf(tournament.workspace_id),
    tournament.start_date &&
      `${fDate(tournament.start_date)}${tournament.end_date ? ` – ${fDate(tournament.end_date)}` : ''}`,
  ]
    .filter(Boolean)
    .join(' · ');

  const chargeHint = dirty
    ? t('label_finance_tournament_hint_save_first')
    : closed
      ? t('label_finance_tournament_hint_closed')
      : price <= 0
        ? t('label_finance_tournament_hint_price')
        : '';

  return (
    <Stack spacing={3}>
      {/* Encabezado: estado y acciones */}
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        alignItems={{ xs: 'stretch', md: 'center' }}
        justifyContent="space-between"
        spacing={2}
      >
        <Stack direction="row" alignItems="center" spacing={1.5} sx={{ minWidth: 0 }}>
          <Tooltip title={dirty ? t('label_finance_tournament_hint_save_first') : t('label_finance_tournament_change_status')}>
            <span>
              <Chip
                variant="soft"
                color={status.color}
                label={t(status.labelKey)}
                disabled={dirty}
                onClick={(event) => setStatusAnchor(event.currentTarget)}
                onDelete={(event) => setStatusAnchor(event.currentTarget)}
                deleteIcon={<Iconify icon="eva:arrow-ios-downward-fill" width={16} />}
              />
            </span>
          </Tooltip>
          {subtitle && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }} noWrap>
              {subtitle}
            </Typography>
          )}
        </Stack>

        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
          <Button
            variant="soft"
            size="small"
            onClick={() => setChargesListOpen(true)}
            startIcon={<Iconify icon="solar:bill-list-bold" />}
          >
            {t('label_finance_tournament_view_charges')}
          </Button>
          <Button
            variant="soft"
            size="small"
            component={RouterLink}
            href={tournamentExpenseHref(paths.dashboard.finanzas.new, tournamentId)}
            startIcon={<Iconify icon="solar:wallet-money-bold" />}
          >
            {t('label_finance_tournament_register_expense')}
          </Button>
          <Tooltip title={chargeHint}>
            <span>
              <Button
                variant="contained"
                size="small"
                disabled={!canCharge}
                onClick={() => setChargesOpen(true)}
                startIcon={<Iconify icon="solar:users-group-rounded-bold" />}
              >
                {t('label_finance_tournament_generate_charges')}
              </Button>
            </span>
          </Tooltip>
          {canOfferDelete(summary) && (
            <Tooltip title={t('label_finance_tournament_delete_tooltip')}>
              <IconButton
                size="small"
                onClick={() => setConfirmDelete(true)}
                sx={{ color: 'text.disabled', '&:hover': { color: 'error.main' } }}
              >
                <Iconify icon="solar:trash-bin-trash-bold" width={20} />
              </IconButton>
            </Tooltip>
          )}
        </Stack>
      </Stack>

      <Menu anchorEl={statusAnchor} open={!!statusAnchor} onClose={() => setStatusAnchor(null)}>
        {TOURNAMENT_STATUS_OPTIONS.map((option) => (
          <MenuItem
            key={option.value}
            selected={option.value === tournament.status}
            onClick={() => handleStatus(option.value)}
          >
            {t(option.labelKey)}
          </MenuItem>
        ))}
      </Menu>

      {closed && (
        <Alert severity="info">
          {t('label_finance_tournament_closed_alert')}
        </Alert>
      )}

      {/* Esperado vs Real */}
      <Grid container spacing={2}>
        <Grid xs={12} md={6}>
          <Card sx={{ ...outlined, p: 2.5, height: 1 }}>
            <Typography variant="overline" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_expected')}
            </Typography>
            <Stack spacing={1.25} sx={{ mt: 1.5 }}>
              <StatRow
                label={t('label_finance_tournament_income_label', {
                  players,
                  price: fCurrency(draft.pricePerPlayer) || '$0',
                })}
                value={expected.income}
              />
              <StatRow label={t('label_finance_tournament_costs')} value={expected.costs} />
              <Divider sx={{ borderStyle: 'dashed' }} />
              <StatRow
                label={t('label_finance_tournament_expected_profit')}
                value={expected.profit}
                emphasis
                signed
              />
              <StatRow
                label={t('label_finance_tournament_break_even')}
                value={expected.breakEvenPrice}
                hint={
                  expected.breakEvenPrice === null
                    ? t('label_finance_tournament_break_even_hint_no_players')
                    : t('label_finance_tournament_break_even_hint')
                }
              />
            </Stack>
          </Card>
        </Grid>

        <Grid xs={12} md={6}>
          <Card sx={{ ...outlined, p: 2.5, height: 1 }}>
            <Typography variant="overline" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_real_to_date')}
            </Typography>
            {summaryError ? (
              <Typography variant="body2" sx={{ mt: 2, color: 'error.main' }}>
                {t('label_finance_tournament_real_load_error', { message: summaryError.message })}
              </Typography>
            ) : !real ? (
              <Box sx={{ py: 3 }}>
                <LinearProgress />
              </Box>
            ) : (
              <Stack spacing={1.25} sx={{ mt: 1.5 }}>
                <Box>
                  <StatRow
                    label={t('label_finance_tournament_collected')}
                    value={real.collected}
                    suffix={t('label_finance_tournament_of_expected', { amount: fCurrency(expected.income) || '$0' })}
                  />
                  <LinearProgress
                    variant="determinate"
                    color="success"
                    value={percentOf(real.collected, expected.income)}
                    sx={{ height: 8, borderRadius: 1, mt: 0.75 }}
                  />
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {real.charges_count
                      ? t('label_finance_tournament_charges_summary', {
                          paid: real.paid_full_charges,
                          total: real.charges_count,
                          billed: fCurrency(real.billed) || '$0',
                          pending: fCurrency(real.pending) || '$0',
                        })
                      : t('label_finance_tournament_no_charges')}
                  </Typography>
                </Box>
                <Box>
                  <StatRow
                    label={t('label_finance_tournament_spent')}
                    value={real.spent}
                    suffix={t('label_finance_tournament_of_budgeted', { amount: fCurrency(expected.costs) || '$0' })}
                  />
                  <LinearProgress
                    variant="determinate"
                    color={Number(real.spent) > expected.costs ? 'error' : 'primary'}
                    value={percentOf(real.spent, expected.costs)}
                    sx={{ height: 8, borderRadius: 1, mt: 0.75 }}
                  />
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {real.expenses_count
                      ? `${t(
                          real.expenses_count === 1
                            ? 'label_finance_tournament_expense_one'
                            : 'label_finance_tournament_expenses_n',
                          { count: real.expenses_count }
                        )}${
                          Number(real.unassigned_spent)
                            ? ` · ${t('label_finance_tournament_unassigned_spent', {
                                amount: fCurrency(real.unassigned_spent),
                              })}`
                            : ''
                        }`
                      : t('label_finance_tournament_no_expenses')}
                  </Typography>
                </Box>
                <Divider sx={{ borderStyle: 'dashed' }} />
                <StatRow label={t('label_finance_tournament_real_profit')} value={real.profit} emphasis signed />
              </Stack>
            )}
          </Card>
        </Grid>
      </Grid>

      {/* Datos del torneo */}
      <Card sx={{ ...outlined, p: 2.5 }}>
        <Typography variant="subtitle1" sx={{ mb: 2 }}>
          {t('label_finance_tournament_data')}
        </Typography>
        <Grid container spacing={2}>
          <Grid xs={12} md={6}>
            <TextField
              fullWidth
              size="small"
              label={t('label_finance_tournament_name')}
              value={draft.name}
              onChange={(event) => setField('name')(event.target.value)}
              inputProps={{ maxLength: 120 }}
            />
          </Grid>
          <Grid xs={12} md={6}>
            <TextField
              select
              fullWidth
              size="small"
              label={t('label_finance_tournament_category_optional')}
              value={draft.workspaceId}
              onChange={(event) => setField('workspaceId')(event.target.value)}
            >
              <MenuItem value="">{t('label_finance_tournament_no_category')}</MenuItem>
              {categories.map((category) => (
                <MenuItem key={category.id} value={category.id}>
                  {category.name}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <OptionalDateField
              label={t('label_finance_tournament_start_optional')}
              value={draft.startDate}
              onChange={setField('startDate')}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <OptionalDateField
              label={t('label_finance_tournament_end_optional')}
              value={draft.endDate}
              onChange={setField('endDate')}
              minDate={draft.startDate}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <NumberField
              fullWidth
              size="small"
              label={t('label_finance_tournament_expected_players')}
              value={draft.expectedPlayers}
              onChange={(value) => setField('expectedPlayers')(Math.trunc(value))}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <NumberField
              fullWidth
              size="small"
              label={t('label_finance_tournament_price_per_player')}
              value={draft.pricePerPlayer}
              onChange={setField('pricePerPlayer')}
            />
          </Grid>
          <Grid xs={12}>
            <TextField
              fullWidth
              size="small"
              label={t('label_finance_tournament_notes_optional')}
              value={draft.notes}
              onChange={(event) => setField('notes')(event.target.value)}
              inputProps={{ maxLength: 280 }}
            />
          </Grid>
        </Grid>
      </Card>

      {/* Líneas de costo */}
      <Card sx={{ ...outlined }}>
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          alignItems={{ xs: 'stretch', sm: 'center' }}
          justifyContent="space-between"
          sx={{ p: 2.5 }}
        >
          <Box>
            <Typography variant="subtitle1">{t('label_finance_tournament_costs_title')}</Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_costs_subtitle')}
            </Typography>
          </Box>
          <Button
            variant="soft"
            size="small"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => setLineDialog({ open: true, line: null })}
            disabled={draft.lines.length >= MAX_TOURNAMENT_LINES}
          >
            {t('label_finance_tournament_add_cost')}
          </Button>
        </Stack>

        <TableContainer sx={{ overflowX: 'auto' }}>
          <Table size="small" sx={{ minWidth: 720 }}>
            <TableHead>
              <TableRow>
                <TableCell>{t('label_finance_tournament_col_cost')}</TableCell>
                <TableCell>{t('label_finance_tournament_col_type')}</TableCell>
                <TableCell align="right">{t('label_finance_tournament_col_amount')}</TableCell>
                <TableCell align="right">{t('label_finance_tournament_col_budgeted')}</TableCell>
                <TableCell sx={{ minWidth: 180 }}>{t('label_finance_tournament_col_spent')}</TableCell>
                <TableCell align="right" sx={{ width: 120 }} />
              </TableRow>
            </TableHead>
            <TableBody>
              {expected.lines.length === 0 && (
                <TableRow>
                  <TableCell
                    colSpan={6}
                    sx={{ py: 4, textAlign: 'center', color: 'text.secondary' }}
                  >
                    {t('label_finance_tournament_costs_empty')}
                  </TableCell>
                </TableRow>
              )}
              {expected.lines.map((line) => {
                const lineSpent = spent[line.id]?.spent || 0;
                const over = lineSpent > line.expected_total;
                const saved = !isLocalLineId(line.id);
                return (
                  <TableRow key={line.id} hover>
                    <TableCell>
                      <Typography variant="subtitle2">{line.name}</Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                        {line.category}
                        {line.notes ? ` · ${line.notes}` : ''}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Chip
                        size="small"
                        variant="soft"
                        color={line.per_player ? 'info' : 'default'}
                        label={line.per_player ? t('label_finance_tournament_type_per_player') : t('label_finance_tournament_type_fixed')}
                      />
                    </TableCell>
                    <TableCell align="right">{fCurrency(line.amount)}</TableCell>
                    <TableCell align="right">
                      <Typography variant="subtitle2">
                        {fCurrency(line.expected_total) || '$0'}
                      </Typography>
                      {line.per_player && (
                        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                          × {players}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      {saved ? (
                        <>
                          <LinearProgress
                            variant="determinate"
                            color={over ? 'error' : 'primary'}
                            value={percentOf(lineSpent, line.expected_total)}
                            sx={{ height: 6, borderRadius: 1, mb: 0.5 }}
                          />
                          <Typography
                            variant="caption"
                            sx={{ color: over ? 'error.main' : 'text.secondary' }}
                          >
                            {t('label_finance_tournament_amount_of_amount', {
                              spent: fCurrency(lineSpent) || '$0',
                              total: fCurrency(line.expected_total) || '$0',
                            })}
                          </Typography>
                        </>
                      ) : (
                        <Typography variant="caption" sx={{ color: 'text.disabled' }}>
                          {t('label_finance_tournament_unsaved')}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                      {saved && (
                        <Tooltip title={t('label_finance_tournament_register_line_expense')}>
                          <IconButton
                            size="small"
                            component={RouterLink}
                            href={tournamentExpenseHref(
                              paths.dashboard.finanzas.new,
                              tournamentId,
                              line.id
                            )}
                          >
                            <Iconify icon="solar:wallet-money-bold" width={18} />
                          </IconButton>
                        </Tooltip>
                      )}
                      <Tooltip title={t('label_finance_tournament_edit')}>
                        <IconButton
                          size="small"
                          onClick={() => setLineDialog({ open: true, line })}
                        >
                          <Iconify icon="solar:pen-bold" width={18} />
                        </IconButton>
                      </Tooltip>
                      <Tooltip title={t('label_finance_tournament_remove')}>
                        <IconButton
                          size="small"
                          onClick={() =>
                            setDraft((prev) => ({
                              ...prev,
                              lines: removeLine(prev.lines, line.id),
                            }))
                          }
                          sx={{ '&:hover': { color: 'error.main' } }}
                        >
                          <Iconify icon="solar:trash-bin-trash-bold" width={18} />
                        </IconButton>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      </Card>

      {dirty && (
        <Card
          sx={{
            ...outlined,
            position: 'sticky',
            bottom: 16,
            zIndex: 2,
            p: 2,
            bgcolor: (theme) => theme.palette.background.neutral,
          }}
        >
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={1.5}
            alignItems={{ xs: 'stretch', sm: 'center' }}
            justifyContent="space-between"
          >
            <Alert severity="warning" sx={{ py: 0, bgcolor: 'transparent' }}>
              {stale
                ? t('label_finance_tournament_stale_alert')
                : t('label_finance_tournament_dirty_alert')}
            </Alert>
            <Stack direction="row" spacing={1} justifyContent="flex-end">
              <Button variant="soft" color="inherit" onClick={handleDiscard}>
                {t('label_finance_tournament_discard')}
              </Button>
              <LoadingButton variant="contained" loading={saving} onClick={handleSave}>
                {t('label_finance_tournament_save_changes')}
              </LoadingButton>
            </Stack>
          </Stack>
        </Card>
      )}

      {lineDialog.open && (
        <FinanceTournamentLineDialog
          open
          line={lineDialog.line}
          players={players}
          onClose={() => setLineDialog({ open: false, line: null })}
          onSave={(line) => {
            setDraft((prev) => ({ ...prev, lines: upsertLine(prev.lines, line) }));
            setLineDialog({ open: false, line: null });
          }}
        />
      )}

      {chargesOpen && (
        <FinanceTournamentChargesDialog
          open
          tournament={tournament}
          onClose={() => setChargesOpen(false)}
          onShowCharges={() => {
            setChargesOpen(false);
            setChargesListOpen(true);
          }}
        />
      )}

      {chargesListOpen && (
        <FinanceTournamentChargesListDialog
          open
          tournament={tournament}
          onClose={() => setChargesListOpen(false)}
        />
      )}

      <ConfirmDialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        title={t('label_finance_tournament_delete_title')}
        content={t('label_finance_tournament_delete_confirm', {
          name: tournament.name,
          interpolation: { escapeValue: false },
        })}
        action={
          <LoadingButton
            variant="contained"
            color="error"
            loading={deleting}
            onClick={handleDelete}
          >
            {t('label_finance_tournament_delete')}
          </LoadingButton>
        }
      />
    </Stack>
  );
}

// ----------------------------------------------------------------------

function StatRow({ label, value, hint, suffix = '', emphasis = false, signed = false }) {
  const number = Number(value) || 0;
  const color = signed ? profitColor(number) : 'text.primary';
  return (
    <Box>
      <Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={2}>
        <Typography
          variant={emphasis ? 'subtitle2' : 'body2'}
          sx={{ color: emphasis ? 'text.primary' : 'text.secondary' }}
        >
          {label}
        </Typography>
        <Typography
          variant={emphasis ? 'h6' : 'subtitle2'}
          sx={{ color, textAlign: 'right', whiteSpace: 'nowrap' }}
        >
          {value === null || value === undefined ? '—' : fCurrency(number) || '$0'}
          {suffix && (
            <Box component="span" sx={{ typography: 'caption', color: 'text.secondary' }}>
              {suffix}
            </Box>
          )}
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
