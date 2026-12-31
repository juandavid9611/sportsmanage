import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Menu from '@mui/material/Menu';
import Tabs from '@mui/material/Tabs';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import {
  deleteFinanceTournament,
  useGetFinanceTournamentSummary,
} from 'src/actions/finance-tournaments';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';

import { BudgetTracking } from './budget-tracking';
import { useClubFinance } from './use-club-finance';
import { useTournamentPlan } from './use-tournament-plan';
import { FinanceTournamentPlanner } from './finance-tournament-planner';
import { BudgetSummaryCard, BudgetSummaryStrip } from './budget-summary-card';
import { FinanceTournamentLineDialog } from './finance-tournament-line-dialog';
import { FinanceTournamentDataDialog } from './finance-tournament-data-dialog';
import { FinanceTournamentChargesDialog } from './finance-tournament-charges-dialog';
import { FinanceTournamentChargesListDialog } from './finance-tournament-charges-list-dialog';
import { isIncome, trackPlan, planTotals, PLAYER_CHARGES, TOURNAMENT_BLOCKS } from './budget-logic';
import {
  removeLine,
  upsertLine,
  spentByLine,
  draftToBudget,
  isLocalLineId,
  canOfferDelete,
  newLocalLineId,
  priceToBreakEven,
  summaryMovements,
  tournamentExpenseHref,
  tournamentStatusOption,
  TOURNAMENT_STATUS_OPTIONS,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Presupuesto de un torneo (solo admins de finanzas del club). Se ve y se usa igual que el del club —"Planear" y
// "Seguimiento", guardado automático— pero es de un solo torneo y no entra en el mes a mes. Lo real viene del
// resumen de la API: los cobros del torneo y los egresos ligados a él o a cada costo.

export function FinanceTournamentPanel({ tournament }) {
  const { t } = useTranslation();
  const router = useRouter();
  const tournamentId = tournament.id;
  const { categories, categoryNameOf } = useClubFinance();
  const { summary, summaryError } = useGetFinanceTournamentSummary(tournamentId);
  const { draft, change, flush, reload, saveStatus, changeStatus } = useTournamentPlan(tournament);

  const [view, setView] = useState(tournament.status === 'planeado' ? 'plan' : 'track');
  const [dialog, setDialog] = useState(null); // 'data' | 'charge' | 'charges' | 'delete'
  const [editingLine, setEditingLine] = useState(null);
  const [removingLine, setRemovingLine] = useState(null);
  const [statusAnchor, setStatusAnchor] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const playersName = t('label_finance_tournament_players');
  const budget = useMemo(() => draftToBudget(draft, playersName), [draft, playersName]);
  const { items, plan } = budget;
  const totals = planTotals(items, plan);
  const spent = spentByLine(summary);
  const real = summary?.real;
  const status = tournamentStatusOption(tournament.status);
  const closed = tournament.status === 'cerrado';

  // Acciones que dependen de lo guardado: primero se guarda lo pendiente. Si falla, el aviso ya está en pantalla.
  const afterSaving = async (action) => {
    try {
      await flush();
    } catch {
      return;
    }
    await action();
  };

  const handleStatus = async (value) => {
    setStatusAnchor(null);
    if (value === tournament.status) return;
    try {
      await changeStatus(value);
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
      setDialog(null);
    } finally {
      setDeleting(false);
    }
  };

  // Un costo ya guardado puede tener egresos; si el resumen no ha cargado, se trata como si los tuviera.
  const mayHaveExpenses = (line) => !isLocalLineId(line.id) && (!real || spent[line.id]?.count > 0);

  const dropLine = (line) => {
    change((prev) => ({ lines: removeLine(prev.lines, line.id) }));
    setRemovingLine(null);
    // Sin "Deshacer" si tenía egresos (ya se pidió confirmar): el costo volvería con otro id y sin ellos.
    if (mayHaveExpenses(line)) {
      toast.success(t('label_finance_tournament_cost_removed'));
      return;
    }
    toast.success(t('label_finance_tournament_cost_removed'), {
      action: {
        label: t('label_budget_undo'),
        // Vuelve como un costo nuevo: la API no acepta de nuevo un id que ya se quitó.
        onClick: () =>
          change((prev) => ({ lines: [...prev.lines, { ...line, id: newLocalLineId() }] })),
      },
    });
  };

  const subtitle = [
    categoryNameOf(draft.workspaceId),
    draft.startDate &&
      `${fDate(draft.startDate)}${draft.endDate ? ` – ${fDate(draft.endDate)}` : ''}`,
  ]
    .filter(Boolean)
    .join(' · ');

  let chargeHint = '';
  if (closed) chargeHint = t('label_finance_tournament_hint_closed');
  else if (!(draft.pricePerPlayer > 0)) chargeHint = t('label_finance_tournament_hint_price');

  const short = totals.income > 0 && totals.expense > totals.income;

  const movements = summaryMovements(summary);
  const detailOf = (side) => (side === 'income' ? { onClick: () => setDialog('charges') } : null);

  const planView = (
    <Box
      sx={{
        gap: 3,
        display: 'grid',
        alignItems: 'start',
        gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(0,1fr) 340px' },
      }}
    >
      <Stack spacing={3} sx={{ minWidth: 0 }}>
        <BudgetSummaryStrip totals={totals} blocks={TOURNAMENT_BLOCKS} />
        <FinanceTournamentPlanner
          tournamentId={tournamentId}
          draft={draft}
          budget={budget}
          totals={totals}
          onChange={change}
          onEditLine={setEditingLine}
          onRemoveLine={(line) => (mayHaveExpenses(line) ? setRemovingLine(line) : dropLine(line))}
        />
      </Stack>
      <Box sx={{ position: { md: 'sticky' }, top: { md: 88 } }}>
        <BudgetSummaryCard
          title={t('label_finance_tournament_budget')}
          totals={totals}
          blocks={TOURNAMENT_BLOCKS}
          caption={
            short &&
            t('label_finance_tournament_short_hint', { amount: fCurrency(priceToBreakEven(draft)) })
          }
        >
          {['saving', 'saved'].includes(saveStatus) && (
            <Typography
              role="status"
              variant="caption"
              sx={{ textAlign: 'center', color: 'text.secondary' }}
            >
              {t(saveStatus === 'saving' ? 'label_budget_saving' : 'label_budget_saved')}
            </Typography>
          )}
        </BudgetSummaryCard>
      </Box>
    </Box>
  );

  const renderTracking = () => {
    if (summaryError) {
      return (
        <Alert severity="error">
          {t('label_finance_tournament_real_load_error', { message: summaryError.message })}
        </Alert>
      );
    }
    if (!real) return <LoadingScreen sx={{ py: 10 }} />;
    return (
      <BudgetTracking
        expense={trackPlan({
          items: items.filter((item) => !isIncome(item)),
          plan,
          movements: movements.expense,
        })}
        income={trackPlan({
          items: items.filter((item) => item.category === PLAYER_CHARGES),
          plan,
          movements: movements.income,
        })}
        expectedIncome={totals.income}
        resultLabel={t('label_finance_tournament_result')}
        incomeNote={
          real.charges_count
            ? t('label_finance_tournament_charges_summary', {
                paid: real.paid_full_charges,
                total: real.charges_count,
                billed: fCurrency(real.billed),
                pending: fCurrency(real.pending),
              })
            : t('label_finance_tournament_no_charges')
        }
        detailOf={detailOf}
        registerHref={(lineId) =>
          tournamentExpenseHref(paths.dashboard.finanzas.new, tournamentId, lineId)
        }
        onPlan={() => setView('plan')}
      />
    );
  };

  return (
    <>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        alignItems={{ xs: 'stretch', md: 'center' }}
        justifyContent="space-between"
        spacing={2}
        sx={{ mb: 3 }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5} sx={{ minWidth: 0 }}>
          <Tooltip title={t('label_finance_tournament_change_status')}>
            <Chip
              variant="soft"
              color={status.color}
              label={t(status.labelKey)}
              onClick={(event) => setStatusAnchor(event.currentTarget)}
              onDelete={(event) => setStatusAnchor(event.currentTarget)}
              deleteIcon={<Iconify icon="eva:arrow-ios-downward-fill" width={16} />}
            />
          </Tooltip>
          {subtitle && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }} noWrap>
              {subtitle}
            </Typography>
          )}
          <Tooltip title={t('label_finance_tournament_data')}>
            <IconButton
              size="small"
              onClick={() => setDialog('data')}
              aria-label={t('label_finance_tournament_data')}
            >
              <Iconify icon="solar:pen-bold" width={18} />
            </IconButton>
          </Tooltip>
        </Stack>

        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
          <Button
            variant="soft"
            component={RouterLink}
            href={tournamentExpenseHref(paths.dashboard.finanzas.new, tournamentId)}
            startIcon={<Iconify icon="solar:bill-list-bold" />}
          >
            {t('label_finance_tournament_register_expense')}
          </Button>
          <Tooltip title={chargeHint}>
            <span>
              <Button
                variant="contained"
                disabled={!!chargeHint}
                onClick={() => afterSaving(() => setDialog('charge'))}
                startIcon={<Iconify icon="solar:users-group-rounded-bold" />}
              >
                {t('label_finance_tournament_generate_charges')}
              </Button>
            </span>
          </Tooltip>
          {canOfferDelete(summary) && (
            <Tooltip title={t('label_finance_tournament_delete_tooltip')}>
              <IconButton
                onClick={() => setDialog('delete')}
                aria-label={t('label_finance_tournament_delete_title')}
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

      <Tabs value={view} onChange={(event, value) => setView(value)} sx={{ mb: 3 }}>
        <Tab value="plan" label={t('label_budget_tab_plan')} />
        <Tab value="track" label={t('label_budget_tab_track')} />
      </Tabs>

      {closed && (
        <Alert severity="info" sx={{ mb: 3 }}>
          {t('label_finance_tournament_closed_alert')}
        </Alert>
      )}
      {['error', 'conflict'].includes(saveStatus) && (
        <Alert
          severity="error"
          sx={{ mb: 3 }}
          action={
            <Button
              color="inherit"
              size="small"
              onClick={saveStatus === 'conflict' ? reload : () => flush().catch(() => {})}
            >
              {t(
                saveStatus === 'conflict' ? 'label_finance_tournament_reload' : 'label_budget_retry'
              )}
            </Button>
          }
        >
          {t(
            saveStatus === 'conflict'
              ? 'label_finance_tournament_err_save_conflict'
              : 'label_budget_save_error'
          )}
        </Alert>
      )}

      {view === 'plan' ? planView : renderTracking()}

      {editingLine && (
        <FinanceTournamentLineDialog
          open
          line={editingLine}
          players={draft.expectedPlayers}
          onClose={() => setEditingLine(null)}
          onSave={(line) => {
            change((prev) => ({ lines: upsertLine(prev.lines, line) }));
            setEditingLine(null);
          }}
        />
      )}
      {dialog === 'data' && (
        <FinanceTournamentDataDialog
          draft={draft}
          categories={categories}
          onClose={() => setDialog(null)}
          onSave={(data) => {
            change(data);
            setDialog(null);
          }}
        />
      )}
      {dialog === 'charge' && (
        <FinanceTournamentChargesDialog
          open
          tournament={tournament}
          onClose={() => setDialog(null)}
          onShowCharges={() => setDialog('charges')}
        />
      )}
      {dialog === 'charges' && (
        <FinanceTournamentChargesListDialog
          open
          tournament={tournament}
          onClose={() => setDialog(null)}
        />
      )}
      <ConfirmDialog
        open={!!removingLine}
        onClose={() => setRemovingLine(null)}
        title={t('label_finance_tournament_remove_cost')}
        content={t(
          real
            ? 'label_finance_tournament_remove_cost_confirm'
            : 'label_finance_tournament_remove_cost_unknown',
          { name: removingLine?.name }
        )}
        action={
          <Button variant="contained" color="error" onClick={() => dropLine(removingLine)}>
            {t('label_finance_tournament_remove_cost')}
          </Button>
        }
      />
      <ConfirmDialog
        open={dialog === 'delete'}
        onClose={() => setDialog(null)}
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
    </>
  );
}
