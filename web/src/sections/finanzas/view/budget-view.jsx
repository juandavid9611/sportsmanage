import dayjs from 'dayjs';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Tabs from '@mui/material/Tabs';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';

import { paths } from 'src/routes/paths';

import { fCurrency } from 'src/utils/format-number';
import { getPaidAmount } from 'src/utils/payment-request';

import { useGetIncomes } from 'src/actions/incomes';
import { useGetExpenses } from 'src/actions/expenses';
import { DashboardContent } from 'src/layouts/dashboard';
import { useGetClubPaymentRequests } from 'src/actions/paymentRequest';
import { useGetFinanceTournaments } from 'src/actions/finance-tournaments';
import {
  createBudgetItem,
  updateBudgetItem,
  useGetBudgetItems,
  deactivateBudgetItem,
  useGetBudgetQuantities,
} from 'src/actions/budgets';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { BudgetPlanner } from '../budget-planner';
import { useBudgetPlan } from '../use-budget-plan';
import { BudgetProposal } from '../budget-proposal';
import { BudgetTracking } from '../budget-tracking';
import { useClubFinance } from '../use-club-finance';
import { useBudgetHistory } from '../use-budget-history';
import { BudgetItemDialog } from '../budget-item-dialog';
import { FinanceCategoryFilter } from '../finance-category-filter';
import { clubToday, presetRange } from '../finance-summary-params';
import { BudgetSummaryCard, BudgetSummaryStrip } from '../budget-summary-card';
import { ALL_CATEGORIES, filterByCategory, defaultCategoryId } from '../club-finance';
import {
  isIncome,
  trackPlan,
  shiftMonth,
  findConcept,
  rowsToPlan,
  planTotals,
  foreignConcept,
  closedMonths,
  previousMonth,
  PLAYER_CHARGES,
  adjustProposal,
  proposalTotals,
  incomeMovements,
  monthlyAverages,
  proposeFromPlan,
  expenseMovements,
  proposeFromHistory,
} from '../budget-logic';

// ----------------------------------------------------------------------
// Presupuesto mensual del club: "Planear" (una propuesta que se ajusta) y "Seguimiento" (planeado vs real).
// El presupuesto es de todo el club; el filtro "Categoría" solo cambia lo que se ve. Las cuentas están en
// `budget-logic.js` y el guardado automático en `use-budget-plan.js`.
// La URL puede traer ?mes=YYYY-MM&vista=planear|seguimiento (p. ej. desde el Resumen financiero).

const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const monthName = (month) => dayjs(`${month}-01`).format('MMMM');

export function BudgetView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  const { categories } = useClubFinance();
  const [searchParams] = useSearchParams();
  const currentMonth = clubToday().slice(0, 7);
  const [month, setMonth] = useState(() =>
    MONTH_RE.test(searchParams.get('mes') || '') ? searchParams.get('mes') : currentMonth
  );
  const [initialView, setInitialView] = useState(() => searchParams.get('vista'));
  const [categoryId, setCategoryId] = useState(ALL_CATEGORIES);

  const items = useGetBudgetItems({ includeIncome: true });
  const quantities = useGetBudgetQuantities(month);
  const expenses = useGetExpenses(true, month);
  const charges = useGetClubPaymentRequests(true, month);
  const { incomes, incomesLoading, incomesError } = useGetIncomes();
  // Si los torneos no cargan, el presupuesto sigue funcionando sin ellos.
  const { financeTournaments, financeTournamentsLoading } = useGetFinanceTournaments();

  const loading =
    items.budgetItemsLoading ||
    quantities.budgetQuantitiesLoading ||
    expenses.expensesLoading ||
    charges.paymentRequestsLoading ||
    incomesLoading ||
    financeTournamentsLoading;
  const failed =
    items.budgetItemsError || quantities.budgetQuantitiesError || expenses.expensesError;

  const changeMonth = (next) => {
    setInitialView(null);
    setMonth(next);
  };

  const renderContent = () => {
    if (failed) {
      return <EmptyContent filled title={t('label_finanzas_load_error')} sx={{ py: 10 }} />;
    }
    if (loading) return <LoadingScreen />;
    return (
      <BudgetMonth
        key={month}
        month={month}
        currentMonth={currentMonth}
        initialView={initialView}
        categoryId={categoryId}
        allItems={items.budgetItems}
        rows={quantities.budgetQuantities}
        allExpenses={expenses.expenses}
        allCharges={charges.paymentRequests}
        chargesError={!!charges.paymentRequestsError}
        allIncomes={incomes}
        incomesError={!!incomesError}
        tournaments={financeTournaments}
      />
    );
  };

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_budget')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_budget') },
        ]}
        sx={{ mb: 3 }}
      />

      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        justifyContent="space-between"
        spacing={2}
        sx={{ mb: 3 }}
      >
        <Stack direction="row" alignItems="center" spacing={0.5}>
          <IconButton
            aria-label={t('label_budget_previous_month')}
            onClick={() => changeMonth(shiftMonth(month, -1))}
          >
            <Iconify icon="eva:arrow-ios-back-fill" />
          </IconButton>
          <DatePicker
            label={t('label_budget_month')}
            views={['year', 'month']}
            openTo="month"
            format="MMMM YYYY"
            value={dayjs(`${month}-01`)}
            onAccept={(value) => value?.isValid() && changeMonth(value.format('YYYY-MM'))}
            slotProps={{ textField: { size: 'small', sx: { width: { xs: 1, sm: 210 } } } }}
          />
          <IconButton
            aria-label={t('label_budget_next_month')}
            onClick={() => changeMonth(shiftMonth(month, 1))}
          >
            <Iconify icon="eva:arrow-ios-forward-fill" />
          </IconButton>
        </Stack>
        <FinanceCategoryFilter
          value={categoryId}
          onChange={setCategoryId}
          categories={categories}
        />
      </Stack>

      {renderContent()}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function BudgetMonth({
  month,
  currentMonth,
  initialView,
  categoryId,
  allItems,
  rows,
  allExpenses,
  allCharges,
  chargesError,
  allIncomes,
  incomesError,
  tournaments,
}) {
  const { t } = useTranslation();
  const { categories, categoryNameOf, selectedWorkspaceId } = useClubFinance();
  const { plan, setLines, flush, saveStatus } = useBudgetPlan({ month, rows, items: allItems });

  // Se decide al abrir el mes: uno ya planeado que está en curso o pasó interesa por cómo va.
  const [view, setView] = useState(() => {
    if (initialView === 'planear') return 'plan';
    if (initialView === 'seguimiento') return 'track';
    return rows.length > 0 && month <= currentMonth ? 'track' : 'plan';
  });
  const [proposing, setProposing] = useState(() => rows.length === 0);
  const [editing, setEditing] = useState(null);
  const [archiving, setArchiving] = useState(null);

  // ── lo que se ve: el club entero o la categoría filtrada ──
  const items = useMemo(() => filterByCategory(allItems, categoryId), [allItems, categoryId]);
  const incomes = useMemo(
    () =>
      filterByCategory(allIncomes, categoryId).filter((row) => (row.date || '').startsWith(month)),
    [allIncomes, categoryId, month]
  );
  const chargeRows = useMemo(
    () => filterByCategory(allCharges, categoryId, 'group'),
    [allCharges, categoryId]
  );
  const billed = useMemo(
    () =>
      incomeMovements({
        paymentRequests: chargeRows,
        incomes: [],
        amountOf: (request) => request.totalAmount,
      }),
    [chargeRows]
  );
  const billedAmount = billed.reduce((sum, row) => sum + row.amount, 0);

  const hasPlan = items.some((item) => plan[item.id]);
  const planned = planTotals(items, plan);
  // Sin ingresos planeados se cuenta con los cobros que ya se crearon para el mes.
  const totals = {
    ...planned,
    plannedIncome: planned.income,
    income: planned.income || billedAmount,
  };

  // ── historia: propuestas y promedios ──
  const baseMonths = useMemo(() => closedMonths(month, currentMonth), [month, currentMonth]);
  const {
    history,
    historyLoading,
    historyError: monthsError,
  } = useBudgetHistory({
    months: baseMonths,
    incomes: allIncomes,
    tournaments,
    categoryId,
  });
  const historyError = !!monthsError || incomesError; // con datos a medias no se promedia ni se propone
  const averages = useMemo(() => {
    if (historyError) return { byItem: {}, byCategory: {} };
    const expense = monthlyAverages({
      items: allItems.filter((item) => !isIncome(item)),
      months: history.expenses,
    });
    const income = monthlyAverages({ items: allItems.filter(isIncome), months: history.incomes });
    return { byItem: { ...income.byItem, ...expense.byItem }, byCategory: expense.byCategory };
  }, [allItems, history, historyError]);

  const lastMonth = previousMonth(month);
  const {
    budgetQuantities: lastRows,
    budgetQuantitiesLoading: lastLoading,
    budgetQuantitiesError: lastError,
  } = useGetBudgetQuantities(lastMonth);
  const lastPlan = useMemo(() => rowsToPlan(lastRows, items), [lastRows, items]);
  const lastPrices = useMemo(
    () => Object.fromEntries(Object.entries(lastPlan).map(([id, line]) => [id, line.unit_cost])),
    [lastPlan]
  );

  const baseLines = useMemo(() => {
    const historic = (kind, months) => proposeFromHistory({ kind, items: allItems, months });
    const incomeLines = historic('income', history.incomes);
    const repeated = proposeFromPlan(items, lastPlan);
    const repeatsIncome = repeated.some((line) => line.kind === 'income');
    // Sin la historia completa solo se puede repetir un mes que ya traía sus ingresos.
    if (historyError) return { previous: repeatsIncome ? repeated : [], history: [] };
    return {
      previous: repeated.length && !repeatsIncome ? [...incomeLines, ...repeated] : repeated,
      history: [...incomeLines, ...historic('expense', history.expenses)],
    };
  }, [allItems, items, history, historyError, lastPlan]);

  const usedMonths = baseMonths.filter((_, index) => history.expenses[index].length);
  const sources = [
    baseLines.previous.length && {
      id: 'previous',
      icon: 'solar:copy-bold-duotone',
      title: t('label_budget_source_previous', { month: monthName(lastMonth) }),
      description: t('label_budget_source_previous_hint'),
    },
    baseLines.history.length && {
      id: 'history',
      icon: 'solar:history-bold-duotone',
      title: t('label_budget_source_history'),
      description: t('label_budget_source_history_hint', {
        months: [...usedMonths].reverse().map(monthName).join(', '),
      }),
    },
  ].filter(Boolean);

  const [chosenSource, setSource] = useState(null);
  const source = sources.some((row) => row.id === chosenSource) ? chosenSource : sources[0]?.id;
  const [percent, setPercent] = useState(0);
  const [toggled, setToggled] = useState({}); // líneas marcadas o quitadas a mano
  const [applying, setApplying] = useState(false);

  const proposal = adjustProposal(baseLines[source] || [], percent);
  const isSelected = (line) => toggled[line.key] ?? line.recurring;
  const chosenLines = proposal.filter(isSelected);
  // Las propuestas y los cobros del mes son de todo el club: con el filtro en una categoría podrían escribir en
  // conceptos de otra que se llamen igual y no se están viendo. Por eso solo se ofrecen con "Todas".
  const filteredId = categoryId === ALL_CATEGORIES ? '' : categoryId;
  const showProposal =
    proposing && !filteredId && (historyLoading || lastLoading || sources.length > 0);
  const proposed = proposalTotals(chosenLines);
  const shownTotals = showProposal
    ? { ...proposed, income: proposed.income || billedAmount }
    : totals;

  // ── guardar ──
  const newConceptWorkspace = (preferred) =>
    preferred || filteredId || defaultCategoryId({ selectedId: selectedWorkspaceId, categories });

  // El concepto con ese nombre: el activo, el archivado (se reactiva) o uno nuevo.
  const ensureItem = async ({ kind, category, name, unit_cost, workspaceId }) => {
    const found = findConcept(allItems, { kind, category, name });
    if (found?.is_active) return found;
    if (found) {
      return updateBudgetItem(found.id, {
        category: found.category,
        name: found.name,
        unit_cost: found.unit_cost,
        is_active: true,
      });
    }
    return createBudgetItem({ kind, category, name, unit_cost }, newConceptWorkspace(workspaceId));
  };

  // Nunca se escribe en un concepto que el filtro esconde.
  const assertVisible = (lines) => {
    const foreign = foreignConcept({ lines, items: allItems, workspaceId: filteredId });
    if (foreign) {
      throw new Error(
        t('label_budget_concept_elsewhere', {
          name: foreign.name,
          category: categoryNameOf(foreign.workspace_id) || t('label_budget_other_category'),
          interpolation: { escapeValue: false },
        })
      );
    }
  };

  const saveLines = async (lines, { replace = [] } = {}) => {
    assertVisible(lines);
    const next = Object.fromEntries(
      replace.filter((id) => plan[id]).map((id) => [id, { ...plan[id], quantity: 0 }])
    );
    // De uno en uno: así un nombre repetido encuentra el concepto recién creado.
    // eslint-disable-next-line no-restricted-syntax
    for (const line of lines) {
      // eslint-disable-next-line no-await-in-loop
      const id = line.itemId || (await ensureItem(line)).id;
      next[id] = { quantity: line.quantity, unit_cost: line.unit_cost };
    }
    const before = Object.fromEntries(
      Object.keys(next).map((id) => [id, plan[id] || { quantity: 0, unit_cost: 0 }])
    );
    setLines(next);
    await flush();
    return before;
  };

  const undoAction = (before) => ({
    action: { label: t('label_budget_undo'), onClick: () => setLines(before) },
  });

  const handleApply = async () => {
    setApplying(true);
    try {
      const before = await saveLines(chosenLines, { replace: items.map((item) => item.id) });
      setProposing(false);
      setToggled({});
      setPercent(0);
      toast.success(
        t('label_budget_applied', { month: monthName(month) }),
        hasPlan ? undoAction(before) : undefined
      );
    } catch (error) {
      toast.error(error.message);
    } finally {
      setApplying(false);
    }
  };

  const handleAdd = async ({ kind, category, name, unit_cost }) => {
    try {
      assertVisible([{ kind, category, name }]);
      const item = await ensureItem({ kind, category, name, unit_cost });
      setLines({ [item.id]: { quantity: plan[item.id]?.quantity || 1, unit_cost } });
      return true;
    } catch (error) {
      toast.error(error.message);
      return false;
    }
  };

  const plannedCharges = items
    .filter((item) => isIncome(item) && item.category === PLAYER_CHARGES && plan[item.id])
    .reduce((sum, item) => sum + plan[item.id].quantity * plan[item.id].unit_cost, 0);
  // Lo cobrado tal cual, sin redondear: el aviso dice cuánto es y "Usar" planea ese mismo total.
  const chargeLines = useMemo(
    () => proposeFromHistory({ kind: 'income', items: allItems, months: [billed], exact: true }),
    [allItems, billed]
  );
  const chargeLinesAmount = chargeLines.reduce((sum, row) => sum + row.quantity * row.unit_cost, 0);
  const chargesOffer = !filteredId &&
    billedAmount > 0 &&
    plannedCharges !== chargeLinesAmount && {
      count: billed.length,
      amount: billedAmount,
      onUse: async () => {
        try {
          const before = await saveLines(chargeLines, {
            replace: items
              .filter((item) => isIncome(item) && item.category === PLAYER_CHARGES)
              .map((item) => item.id),
          });
          toast.success(t('label_budget_saved'), undoAction(before));
        } catch (error) {
          toast.error(error.message);
        }
      },
    };

  const handleArchive = async () => {
    try {
      await deactivateBudgetItem(archiving.id);
      if (plan[archiving.id]) setLines({ [archiving.id]: { ...plan[archiving.id], quantity: 0 } });
      toast.success(t('label_budget_item_deactivated'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setArchiving(null);
    }
  };

  // ── seguimiento ──
  const expenseTracking = trackPlan({
    items: items.filter((item) => !isIncome(item)),
    plan,
    movements: expenseMovements(filterByCategory(allExpenses, categoryId), tournaments),
  });
  const incomeTracking = trackPlan({
    items: items.filter(isIncome),
    plan,
    movements: incomeMovements({ paymentRequests: chargeRows, incomes, amountOf: getPaidAmount }),
  });
  const { from, to } = presetRange('mes', `${month}-01`);

  // Cuando falta plata: cuántos pagos más del cobro principal la cubren.
  const mainCharge = (
    showProposal ? chosenLines : items.map((item) => ({ ...item, ...plan[item.id] }))
  )
    .filter((row) => isIncome(row) && row.category === PLAYER_CHARGES && row.quantity > 0)
    .sort((a, b) => b.quantity * b.unit_cost - a.quantity * a.unit_cost)[0];
  const missing = shownTotals.income ? shownTotals.expense - shownTotals.income : 0;
  let caption = null;
  if (missing > 0 && mainCharge) {
    caption = t('label_budget_short_hint', {
      count: Math.ceil(missing / mainCharge.unit_cost),
      name: mainCharge.name,
      price: fCurrency(mainCharge.unit_cost),
    });
  } else if (shownTotals.income && !(showProposal ? proposed : planned).income) {
    caption = t('label_budget_income_from_charges');
  }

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
        <BudgetSummaryStrip totals={shownTotals} />
        {filteredId && sources.length > 0 && (
          <Alert severity="info">{t('label_budget_filter_hint')}</Alert>
        )}
        {showProposal && (historyLoading || lastLoading) && <LoadingScreen sx={{ py: 10 }} />}
        {showProposal && !historyLoading && !lastLoading && (
          <BudgetProposal
            sources={sources}
            source={source}
            onSource={(id) => {
              setSource(id);
              setToggled({});
            }}
            percent={percent}
            onPercent={setPercent}
            lines={proposal}
            isSelected={isSelected}
            onToggle={(line) => setToggled((prev) => ({ ...prev, [line.key]: !isSelected(line) }))}
            replaces={hasPlan}
          />
        )}
        {!showProposal && (
          <BudgetPlanner
            items={items}
            plan={plan}
            totals={totals}
            averages={averages}
            lastPrices={lastPrices}
            tournaments={tournaments}
            chargesOffer={chargesOffer}
            clubCategoryOf={(item) =>
              categoryId === ALL_CATEGORIES && categories.length > 1
                ? categoryNameOf(item.workspace_id)
                : ''
            }
            onChangeLine={(id, line) => setLines({ [id]: line })}
            onAdd={handleAdd}
            onEdit={setEditing}
            onArchive={setArchiving}
          />
        )}
      </Stack>

      <Box sx={{ position: { md: 'sticky' }, top: { md: 88 } }}>
        <BudgetSummaryCard
          title={t(showProposal ? 'label_budget_proposal_of' : 'label_budget_plan_of', {
            month: monthName(month),
          })}
          totals={shownTotals}
          caption={caption}
        >
          {showProposal ? (
            <>
              <Button
                size="large"
                variant="contained"
                disabled={applying || !chosenLines.length}
                onClick={handleApply}
              >
                {t(applying ? 'label_budget_saving' : 'label_budget_apply')}
              </Button>
              <Button variant="soft" color="inherit" onClick={() => setProposing(false)}>
                {t(hasPlan ? 'label_budget_keep' : 'label_budget_by_hand')}
              </Button>
            </>
          ) : (
            !filteredId &&
            sources.length > 0 && (
              <Button
                variant="soft"
                startIcon={<Iconify icon="solar:magic-stick-3-bold" />}
                onClick={() => setProposing(true)}
              >
                {t('label_budget_propose')}
              </Button>
            )
          )}
          {!showProposal && saveStatus !== 'idle' && saveStatus !== 'error' && (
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

  return (
    <>
      <Tabs value={view} onChange={(event, value) => setView(value)} sx={{ mb: 3 }}>
        <Tab value="plan" label={t('label_budget_tab_plan')} />
        <Tab value="track" label={t('label_budget_tab_track')} />
      </Tabs>

      {saveStatus === 'error' && (
        <Alert
          severity="error"
          sx={{ mb: 3 }}
          action={
            <Button color="inherit" size="small" onClick={() => flush().catch(() => {})}>
              {t('label_budget_retry')}
            </Button>
          }
        >
          {t('label_budget_save_error')}
        </Alert>
      )}
      {chargesError && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          {t('label_budget_collections_error')}
        </Alert>
      )}
      {incomesError && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          {t('label_budget_incomes_error')}
        </Alert>
      )}
      {(monthsError || lastError) && view === 'plan' && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          {t('label_budget_history_error')}
        </Alert>
      )}

      {view === 'plan' && planView}
      {view === 'track' && !hasPlan && (
        <Alert
          severity="info"
          sx={{ mb: 3 }}
          action={
            <Button color="inherit" size="small" onClick={() => setView('plan')}>
              {t('label_budget_create')}
            </Button>
          }
        >
          {t('label_budget_track_empty', { month: monthName(month) })}
        </Alert>
      )}
      {view === 'track' && (
        <BudgetTracking
          expense={expenseTracking}
          income={incomeTracking}
          expectedIncome={totals.income}
          range={{ from, to }}
          categoryId={categoryId}
          onPlan={() => {
            setProposing(false);
            setView('plan');
          }}
        />
      )}

      {editing && <BudgetItemDialog item={editing} onClose={() => setEditing(null)} />}

      <ConfirmDialog
        open={!!archiving}
        onClose={() => setArchiving(null)}
        title={t('label_budget_item_deactivate')}
        content={t('label_budget_item_deactivate_confirm', { name: archiving?.name })}
        action={
          <Button variant="contained" color="error" onClick={handleArchive}>
            {t('label_budget_item_deactivate')}
          </Button>
        }
      />
    </>
  );
}
