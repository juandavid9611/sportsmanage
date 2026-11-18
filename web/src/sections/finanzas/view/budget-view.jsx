import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { useMemo, useState, useCallback } from 'react';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Tabs from '@mui/material/Tabs';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import LinearProgress from '@mui/material/LinearProgress';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { useGetExpenses } from 'src/actions/expenses';
import { DashboardContent } from 'src/layouts/dashboard';
import { useGetClubPaymentRequests } from 'src/actions/paymentRequest';
import {
  updateBudgetItem,
  useGetBudgetItems,
  saveBudgetQuantities,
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

import { BudgetCatalog } from '../budget-catalog';
import { BudgetItemRow } from '../budget-item-row';
import { useClubFinance } from '../use-club-finance';
import { BudgetItemDialog } from '../budget-item-dialog';
import { FinanceCategoryFilter } from '../finance-category-filter';
import { NO_CATEGORY, summarizeIncome, computeMonthBalance } from '../income-budget';
import {
  ALL_CATEGORIES,
  filterByCategory,
  replaceSelectionFor,
  changedQuantityLines,
} from '../club-finance';
import {
  toggleItem,
  previousMonth,
  copySelection,
  setItemQuantity,
  isSameSelection,
  computeBudgetStatus,
  quantitiesToSelection,
} from '../budget-logic';

// ----------------------------------------------------------------------
// Presupuesto mensual del club. Los ítems fijos (cancha, entrenador...) se definen una vez en el
// catálogo; cada mes solo se seleccionan los que aplican y se ve cómo vamos: presupuestado vs lo
// realmente gastado (egresos ligados al ítem). Las cuentas están en `budget-logic.js`.

function Stat({ label, value, color }) {
  return (
    <Stack spacing={0.5} sx={{ minWidth: 150 }}>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Typography variant="h5" sx={{ color }}>
        {fCurrency(value)}
      </Typography>
    </Stack>
  );
}

// Concepto del cobro (campo `category`) tal como lo muestra el formulario de cobros.
const INCOME_CATEGORY_LABELS = {
  Entrenos: 'category_trainings',
  Sansiones: 'category_sanctions',
  Indumentarias: 'category_gear',
  Torneos: 'tournaments',
  tournament_fine: 'category_tournament_fine',
  [NO_CATEGORY]: 'label_income_no_category',
};

function IncomeProgress({ value, caption }) {
  return (
    <Box>
      <LinearProgress
        variant="determinate"
        value={value}
        color="success"
        sx={{ height: 10, borderRadius: 1, mb: 0.75 }}
      />
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {caption}
      </Typography>
    </Box>
  );
}

// Un ítem de ingreso: un concepto de cobro (Mensualidad, Entrenos...) con lo presupuestado y lo
// recaudado, igual que un ítem de egresos.
function IncomeGroupRow({ group, label }) {
  const { t } = useTranslation();
  return (
    <Stack spacing={1} sx={{ py: 1.5 }}>
      <Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={2}>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle2" noWrap>
            {label}
          </Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {t('label_income_paid_of', { paid: group.paidCount, total: group.count })}
          </Typography>
        </Box>
        <Typography variant="body2" sx={{ textAlign: 'right' }}>
          <Box component="span" sx={{ color: 'success.main', fontWeight: 600 }}>
            {fCurrency(group.collected)}
          </Box>
          {` / ${fCurrency(group.budgeted)}`}
        </Typography>
      </Stack>
      <LinearProgress
        variant="determinate"
        value={group.progress}
        color="success"
        sx={{ height: 6, borderRadius: 1 }}
      />
    </Stack>
  );
}

export function BudgetView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  // Presupuesto de todo el club (no cambia al cambiar de categoría). El filtro "Categoría" solo
  // cambia lo que se ve: ítems, egresos y cobros de esa categoría ("Todas" por defecto).
  const { categories, categoryNameOf } = useClubFinance();
  const [categoryId, setCategoryId] = useState(ALL_CATEGORIES);

  const [tab, setTab] = useState('month');
  const [month, setMonth] = useState(dayjs().format('YYYY-MM'));
  // null = sin cambios locales (se muestra lo guardado); si no, la selección que se está editando.
  const [draft, setDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [pendingMonth, setPendingMonth] = useState(null);
  const [itemDialog, setItemDialog] = useState(null); // null | { item: obj | null }
  const [deactivateTarget, setDeactivateTarget] = useState(null);

  const { budgetItems: allItems, budgetItemsLoading, budgetItemsError } = useGetBudgetItems();
  const {
    budgetQuantities,
    budgetQuantitiesLoaded,
    budgetQuantitiesError,
  } = useGetBudgetQuantities(month);
  const { budgetQuantities: previousQuantities, budgetQuantitiesLoaded: previousLoaded } =
    useGetBudgetQuantities(previousMonth(month));
  const { expenses: allExpenses, expensesLoading, expensesError } = useGetExpenses();
  const {
    paymentRequests: allPaymentRequests,
    paymentRequestsLoading,
    paymentRequestsError,
  } = useGetClubPaymentRequests();

  // La selección del mes ({itemId: quantity}) es de TODO el club; lo filtrado es lo que se muestra.
  const budgetItems = useMemo(() => filterByCategory(allItems, categoryId), [allItems, categoryId]);
  const expenses = useMemo(() => filterByCategory(allExpenses, categoryId), [allExpenses, categoryId]);
  const paymentRequests = useMemo(
    () => filterByCategory(allPaymentRequests, categoryId, 'group'),
    [allPaymentRequests, categoryId]
  );

  const savedSelection = useMemo(() => quantitiesToSelection(budgetQuantities), [budgetQuantities]);
  const selection = draft || savedSelection;
  const dirty = draft !== null && !isSameSelection(draft, savedSelection);

  const status = useMemo(
    () => computeBudgetStatus({ items: budgetItems, selection, expenses, month }),
    [budgetItems, selection, expenses, month]
  );
  const statusByItem = useMemo(() => {
    const map = {};
    status.rows.forEach((row) => {
      map[row.item.id] = row;
    });
    return map;
  }, [status.rows]);

  const income = useMemo(() => summarizeIncome(paymentRequests, month), [paymentRequests, month]);

  const balance = useMemo(
    () => computeMonthBalance(income, status.totals),
    [income, status.totals]
  );

  // Ítems activos, más los desactivados que ese mes tienen cantidad (histórico legible).
  const visibleItems = budgetItems.filter((item) => item.is_active || selection[item.id] > 0);
  // "Copiar mes anterior" con un filtro puesto solo copia los ítems de esa categoría.
  const previousSelection = useMemo(
    () => copySelection(previousQuantities, budgetItems),
    [previousQuantities, budgetItems]
  );
  const canCopy = previousLoaded && Object.keys(previousSelection).length > 0;

  const applyMonth = useCallback((value) => {
    setMonth(dayjs(value).format('YYYY-MM'));
    setDraft(null);
  }, []);

  const handleChangeMonth = useCallback(
    (value) => {
      if (!value || !dayjs(value).isValid()) return;
      const next = dayjs(value).format('YYYY-MM');
      if (next === month) return;
      if (dirty) setPendingMonth(next);
      else applyMonth(value);
    },
    [month, dirty, applyMonth]
  );

  const handleToggle = useCallback(
    (itemId, included) => setDraft((prev) => toggleItem(prev || savedSelection, itemId, included)),
    [savedSelection]
  );

  const handleChangeQuantity = useCallback(
    (itemId, value) =>
      setDraft((prev) => setItemQuantity(prev || savedSelection, itemId, value)),
    [savedSelection]
  );

  const handleCopyPrevious = useCallback(() => {
    setDraft((prev) =>
      replaceSelectionFor(
        prev || savedSelection,
        previousSelection,
        budgetItems.map((item) => item.id)
      )
    );
    toast.success(t('label_budget_copied', { month: previousMonth(month) }));
  }, [previousSelection, savedSelection, budgetItems, month, t]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    try {
      // Solo las líneas que cambiaron (de cualquier categoría, aunque el filtro haya cambiado a mitad
      // de edición): lo demás no se manda, así no se pisa lo que otro admin guardó entretanto.
      await saveBudgetQuantities(month, changedQuantityLines(selection, savedSelection, allItems));
      setDraft(null);
      toast.success(t('label_budget_saved'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setSaving(false);
    }
  }, [month, selection, savedSelection, allItems, t]);

  const handleDeactivate = useCallback(async () => {
    try {
      await deactivateBudgetItem(deactivateTarget.id);
      toast.success(t('label_budget_item_deactivated'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setDeactivateTarget(null);
    }
  }, [deactivateTarget, t]);

  const handleReactivate = useCallback(
    async (item) => {
      try {
        await updateBudgetItem(item.id, {
          category: item.category,
          name: item.name,
          unit_cost: item.unit_cost,
          is_active: true,
        });
        toast.success(t('update_success'));
      } catch (error) {
        toast.error(error.message);
      }
    },
    [t]
  );

  const openCreateItem = useCallback(() => setItemDialog({ item: null }), []);

  if (budgetItemsLoading || expensesLoading) return <LoadingScreen />;

  if (budgetItemsError || expensesError) {
    return (
      <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
        <EmptyContent filled title={t('label_finanzas_load_error')} sx={{ py: 10 }} />
      </DashboardContent>
    );
  }

  const { totals, outOfBudget } = status;
  const noItems = budgetItems.length === 0;
  const emptyMonth =
    budgetQuantitiesLoaded && !budgetItems.some((item) => Number(selection[item.id]) > 0);

  const monthTab = (
    <Stack spacing={3}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ sm: 'center' }}>
        <DatePicker
          label={t('label_budget_month')}
          views={['year', 'month']}
          openTo="month"
          value={dayjs(`${month}-01`)}
          onChange={handleChangeMonth}
          slotProps={{ textField: { size: 'small', sx: { width: { xs: 1, sm: 200 } } } }}
        />

        <Box sx={{ flexGrow: 1 }} />

        <Tooltip title={canCopy ? '' : t('label_budget_copy_empty')}>
          <span>
            <Button
              fullWidth
              variant="soft"
              color="inherit"
              disabled={!canCopy}
              startIcon={<Iconify icon="solar:copy-bold" />}
              onClick={handleCopyPrevious}
            >
              {t('label_budget_copy_previous')}
            </Button>
          </span>
        </Tooltip>

        <LoadingButton variant="contained" loading={saving} disabled={!dirty} onClick={handleSave}>
          {t('label_budget_save')}
        </LoadingButton>
      </Stack>

      {dirty && (
        <Alert severity="info" variant="outlined">
          {t('label_budget_unsaved')}
        </Alert>
      )}

      {totals.over && (
        <Alert severity="error" variant="outlined">
          {t('label_budget_over_alert', { amount: fCurrency(-totals.remaining) })}
        </Alert>
      )}

      {!paymentRequestsError && !paymentRequestsLoading && (
        <Card>
          <CardHeader title={t('label_income_balance')} subheader={t('label_income_balance_hint')} />
          <Stack direction="row" flexWrap="wrap" gap={4} sx={{ p: 3 }}>
            <Stat
              label={t('label_income_balance_expected')}
              value={balance.expected}
              color={balance.expectedNegative ? 'error.main' : 'success.main'}
            />
            <Stat
              label={t('label_income_balance_actual')}
              value={balance.actual}
              color={balance.actualNegative ? 'error.main' : 'success.main'}
            />
          </Stack>
        </Card>
      )}

      <Card>
        <CardHeader title={t('label_income_of_month')} subheader={t('label_income_of_month_hint')} />
        <Stack spacing={2.5} sx={{ p: 3 }}>
          {paymentRequestsError ? (
            <Alert severity="warning" variant="outlined">
              {t('label_budget_collections_error')}
            </Alert>
          ) : paymentRequestsLoading ? (
            <LinearProgress />
          ) : income.count === 0 ? (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('label_income_empty')}
            </Typography>
          ) : (
            <>
              <Stack direction="row" flexWrap="wrap" gap={4}>
                <Stat label={t('label_budget_budgeted')} value={income.budgeted} />
                <Stat label={t('label_income_collected')} value={income.collected} color="success.main" />
                <Stat label={t('label_budget_collections_pending')} value={income.pending} color="warning.main" />
              </Stack>

              <IncomeProgress
                value={income.progress}
                caption={t('label_income_progress', {
                  percent: Math.round(income.progress),
                  paid: income.paidCount,
                  total: income.count,
                })}
              />

              <Divider sx={{ borderStyle: 'dashed' }} />

              <Stack divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
                {income.groups.map((group) => (
                  <IncomeGroupRow
                    key={group.category}
                    group={group}
                    label={
                      INCOME_CATEGORY_LABELS[group.category]
                        ? t(INCOME_CATEGORY_LABELS[group.category])
                        : group.category
                    }
                  />
                ))}
              </Stack>
            </>
          )}
        </Stack>
      </Card>

      <Card>
        <CardHeader title={t('label_budget_how_we_are_doing')} />
        <Stack spacing={2.5} sx={{ p: 3 }}>
          <Stack direction="row" flexWrap="wrap" gap={4}>
            <Stat label={t('label_budget_budgeted')} value={totals.budgeted} />
            <Stat label={t('label_budget_spent')} value={totals.spent} />
            <Stat
              label={t(totals.over ? 'label_budget_over' : 'label_budget_remaining')}
              value={Math.abs(totals.remaining)}
              color={totals.over ? 'error.main' : 'success.main'}
            />
          </Stack>

          <Box>
            <LinearProgress
              variant="determinate"
              value={totals.progress}
              color={totals.over ? 'error' : 'primary'}
              sx={{ height: 10, borderRadius: 1, mb: 0.75 }}
            />
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_budget_progress', { percent: Math.round(totals.progress) })}
            </Typography>
          </Box>

          <Divider sx={{ borderStyle: 'dashed' }} />

          <Stack spacing={1}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={2}>
              <Box>
                <Typography variant="subtitle2">{t('label_budget_out_title')}</Typography>
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {outOfBudget.count > 0
                    ? t('label_budget_out_count', { count: outOfBudget.count })
                    : t('label_budget_out_none')}
                </Typography>
              </Box>
              <Typography variant="subtitle1">{fCurrency(outOfBudget.amount)}</Typography>
            </Stack>

            <Stack direction="row" justifyContent="space-between" alignItems="center">
              <Typography variant="subtitle2">{t('label_budget_spent_all')}</Typography>
              <Typography variant="subtitle1">{fCurrency(totals.spentAll)}</Typography>
            </Stack>
          </Stack>

          <Button
            component={RouterLink}
            href={paths.dashboard.finanzas.root}
            size="small"
            color="inherit"
            endIcon={<Iconify icon="eva:arrow-ios-forward-fill" />}
            sx={{ alignSelf: 'flex-start' }}
          >
            {t('label_budget_view_expenses')}
          </Button>
        </Stack>
      </Card>

      <Card>
        <CardHeader title={t('label_budget_items_of_month')} />

        {noItems ? (
          <EmptyContent
            title={t('label_budget_empty_items_title')}
            description={t('label_budget_empty_items_desc')}
            action={
              <Button
                variant="contained"
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() => {
                  setTab('items');
                  openCreateItem();
                }}
                sx={{ mt: 3 }}
              >
                {t('label_budget_create_items')}
              </Button>
            }
            sx={{ py: 8 }}
          />
        ) : (
          <>
            {!budgetQuantitiesLoaded && !budgetQuantitiesError && <LinearProgress />}

            {budgetQuantitiesError && (
              <Alert severity="error" variant="outlined" sx={{ mx: 3, mb: 2 }}>
                {t('label_finanzas_load_error')}
              </Alert>
            )}

            {emptyMonth && (
              <Stack
                spacing={1.5}
                alignItems="flex-start"
                sx={{
                  mx: { xs: 2, sm: 3 },
                  mb: 1,
                  p: 2.5,
                  borderRadius: 1.5,
                  bgcolor: (theme) => theme.palette.background.neutral,
                }}
              >
                <Typography variant="subtitle2">{t('label_budget_empty_month_title')}</Typography>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t(canCopy ? 'label_budget_empty_month_desc' : 'label_budget_empty_month_desc_nocopy')}
                </Typography>
                {canCopy && (
                  <Button
                    variant="soft"
                    startIcon={<Iconify icon="solar:copy-bold" />}
                    onClick={handleCopyPrevious}
                  >
                    {t('label_budget_copy_previous')}
                  </Button>
                )}
              </Stack>
            )}

            <Stack
              divider={<Divider sx={{ borderStyle: 'dashed' }} />}
              sx={{ px: { xs: 1, sm: 2 }, pb: 1 }}
            >
              {visibleItems.map((item) => (
                <BudgetItemRow
                  key={item.id}
                  item={item}
                  status={statusByItem[item.id]}
                  categoryLabel={categoryNameOf(item.workspace_id)}
                  onToggle={handleToggle}
                  onChangeQuantity={handleChangeQuantity}
                />
              ))}
            </Stack>
          </>
        )}
      </Card>
    </Stack>
  );

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_budget')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_budget') },
        ]}
        action={
          <FinanceCategoryFilter value={categoryId} onChange={setCategoryId} categories={categories} />
        }
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      <Tabs value={tab} onChange={(event, value) => setTab(value)} sx={{ mb: { xs: 3, md: 4 } }}>
        <Tab value="month" label={t('label_budget_tab_month')} />
        <Tab value="items" label={t('label_budget_tab_items')} />
      </Tabs>

      {tab === 'month' ? (
        monthTab
      ) : (
        <BudgetCatalog
          items={budgetItems}
          categoryNameOf={categoryNameOf}
          onAdd={openCreateItem}
          onEdit={(item) => setItemDialog({ item })}
          onDeactivate={setDeactivateTarget}
          onReactivate={handleReactivate}
        />
      )}

      {itemDialog && (
        <BudgetItemDialog
          open
          item={itemDialog.item}
          onClose={() => setItemDialog(null)}
        />
      )}

      <ConfirmDialog
        open={!!deactivateTarget}
        onClose={() => setDeactivateTarget(null)}
        title={t('label_budget_item_deactivate')}
        content={t('label_budget_item_deactivate_confirm', { name: deactivateTarget?.name })}
        action={
          <Button variant="contained" color="error" onClick={handleDeactivate}>
            {t('label_budget_item_deactivate')}
          </Button>
        }
      />

      <ConfirmDialog
        open={!!pendingMonth}
        onClose={() => setPendingMonth(null)}
        title={t('label_budget_unsaved_title')}
        content={t('label_budget_unsaved_content')}
        action={
          <Button
            variant="contained"
            color="error"
            onClick={() => {
              applyMonth(`${pendingMonth}-01`);
              setPendingMonth(null);
            }}
          >
            {t('label_budget_discard')}
          </Button>
        }
      />
    </DashboardContent>
  );
}
