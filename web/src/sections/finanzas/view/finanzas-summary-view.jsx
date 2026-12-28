import dayjs from 'dayjs';
import { useMemo, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import Grid from '@mui/material/Unstable_Grid2';
import TextField from '@mui/material/TextField';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';
import ButtonBase from '@mui/material/ButtonBase';
import LinearProgress from '@mui/material/LinearProgress';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { isAccountActive } from 'src/utils/bank-account';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useGetFinanceSummary } from 'src/actions/finance-summary';

import { EmptyContent } from 'src/components/empty-content';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useClubFinance } from '../use-club-finance';
import { BudgetMonthCard } from '../budget-month-card';
import { monthLink } from '../finance-summary-charts-logic';
import { FinanceCategoryFilter } from '../finance-category-filter';
import { kpiLink, KPI_CARDS, formatMoney } from '../finance-summary-kpis';
import { FinanceSummaryKpiCard, FinanceSummaryKpiCardSkeleton } from '../finance-summary-kpi-card';
import {
  CashFlowChart,
  ExpenseFunnel,
  ReceivablesAgingChart,
  IncomeCompositionChart,
  ExpenseCompositionChart,
  MonthlyIncomeExpenseChart,
} from '../finance-summary-charts';
import {
  ALL,
  clubToday,
  presetRange,
  chargesLink,
  incomesLink,
  accountLink,
  summaryQuery,
  movementsLink,
  PERIOD_PRESETS,
  parseSummaryParams,
  serializeSummaryParams,
} from '../finance-summary-params';

// ----------------------------------------------------------------------
// Resumen financiero del club. Todo llega calculado de
// GET /finance/summary con los filtros de la URL (?periodo=&desde=&hasta=&categoria=&cuenta=) y cada número lleva a
// su vista de detalle con los mismos filtros.

export function FinanzasSummaryView() {
  const { t } = useTranslation();
  const router = useRouter();
  const { categories } = useClubFinance();
  const { bankAccounts } = useGetBankAccounts();

  const [searchParams, setSearchParams] = useSearchParams();
  // Hoy en Bogotá, como la API (no el reloj del navegador).
  const today = clubToday();
  const filters = useMemo(() => parseSummaryParams(searchParams, today), [searchParams, today]);

  const setFilters = useCallback(
    (patch) => {
      const next = { ...filters, ...patch };
      if (patch.preset && patch.preset !== 'personalizado') {
        Object.assign(next, presetRange(patch.preset, today));
      }
      setSearchParams(serializeSummaryParams(next), { replace: true });
    },
    [filters, setSearchParams, today]
  );

  const handleCustomDate = (field) => (value) => {
    if (!value || !dayjs(value).isValid()) return;
    const range = {
      from: filters.from,
      to: filters.to,
      [field]: dayjs(value).format('YYYY-MM-DD'),
    };
    if (range.from > range.to) return;
    setFilters({ preset: 'personalizado', ...range });
  };

  const {
    summary: lastSummary,
    summaryLoading,
    summaryError,
    summaryValidating,
  } = useGetFinanceSummary(summaryQuery(filters));
  // Con un error (p. ej. un rango de más de 3 años) no se dejan en pantalla los números del filtro anterior.
  const summary = summaryError ? null : lastSummary;

  const byCategory = filters.categoryId !== ALL;
  const byAccount = filters.bankAccountId !== ALL;
  const kpis = summary?.kpis;

  const captionOf = (key) => {
    if (!kpis) return null;
    if (key === 'collection_rate') {
      if (byAccount) return t('label_kpi_not_by_account');
      const { collected, billed } = kpis.collection_rate;
      return t('label_kpi_billed_in_period', {
        collected: formatMoney(collected),
        billed: formatMoney(billed),
      });
    }
    if (key === 'receivables') {
      return t('label_kpi_debtors', {
        count: kpis.receivables.debtors,
        charges: kpis.receivables.charges,
      });
    }
    if ((key === 'cash_balance' || key === 'cash_months') && byCategory)
      return t('label_kpi_club_cash');
    if (key === 'cash_months' && kpis.cash_months.value === null) return t('label_kpi_no_expenses');
    if (key === 'total_income') {
      return t('label_kpi_income_split', {
        charges: formatMoney(summary.income.payment_income),
        other: formatMoney(summary.income.other_income),
      });
    }
    return null;
  };

  const valueColorOf = (key) => {
    if (!kpis) return undefined;
    if (key === 'cash_months') return `${kpis.cash_months.level}.main`;
    if (key === 'net_balance' || key === 'operating_margin') {
      return (kpis[key].value ?? 0) < 0 ? 'error.main' : undefined;
    }
    return undefined;
  };

  const nothingYet =
    summary &&
    !summary.income.total_income &&
    !summary.income.expenses_paid &&
    !summary.kpis.receivables.value &&
    !summary.accounts.length;

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_finanzas_summary')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_finanzas_summary') },
        ]}
        sx={{ mb: 3 }}
      />

      {/* ── filtros globales (en la URL) ─────────────────────────────── */}
      <Card sx={{ p: 2.5, mb: 3, position: 'relative' }}>
        {summaryValidating && summary && (
          <LinearProgress sx={{ position: 'absolute', top: 0, left: 0, right: 0, height: 2 }} />
        )}
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 2 }} alignItems="center">
          <TextField
            select
            size="small"
            label={t('label_summary_period')}
            value={filters.preset}
            onChange={(event) => setFilters({ preset: event.target.value })}
            sx={{ minWidth: 180 }}
          >
            {PERIOD_PRESETS.map((preset) => (
              <MenuItem key={preset} value={preset}>
                {t(`label_summary_period_${preset}`)}
              </MenuItem>
            ))}
          </TextField>

          {filters.preset === 'personalizado' && (
            <>
              <DatePicker
                label={t('label_summary_from')}
                value={dayjs(filters.from)}
                maxDate={dayjs(filters.to)}
                onChange={handleCustomDate('from')}
                slotProps={{ textField: { size: 'small', sx: { width: 170 } } }}
              />
              <DatePicker
                label={t('label_summary_to')}
                value={dayjs(filters.to)}
                minDate={dayjs(filters.from)}
                onChange={handleCustomDate('to')}
                slotProps={{ textField: { size: 'small', sx: { width: 170 } } }}
              />
            </>
          )}

          <FinanceCategoryFilter
            value={filters.categoryId}
            onChange={(value) => setFilters({ categoryId: value })}
            categories={categories}
          />

          <TextField
            select
            size="small"
            label={t('label_account')}
            value={filters.bankAccountId}
            onChange={(event) => setFilters({ bankAccountId: event.target.value })}
            sx={{ minWidth: 180 }}
          >
            <MenuItem value={ALL}>{t('label_summary_all_accounts')}</MenuItem>
            {bankAccounts.map((account) => (
              <MenuItem key={account.id} value={account.id}>
                {account.name}
              </MenuItem>
            ))}
          </TextField>

          <Box sx={{ flexGrow: 1 }} />

          {summary && (
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_summary_period_range', {
                from: fDate(summary.period.from),
                to: fDate(summary.period.to),
                prevFrom: fDate(summary.period.previous_from),
                prevTo: fDate(summary.period.previous_to),
              })}
            </Typography>
          )}
        </Stack>
      </Card>

      {summaryError && (
        <EmptyContent
          filled
          title={t('label_finanzas_load_error')}
          description={summaryError.message}
          sx={{ py: 10 }}
        />
      )}

      {/* ── conciliación: plata cobrada que no llegó a ninguna cuenta ─── */}
      {summary?.reconciliation?.amount > 0 && (
        <Alert
          severity="warning"
          sx={{ mb: 3 }}
          action={
            <Button
              color="inherit"
              size="small"
              component={RouterLink}
              href={chargesLink({ status: 'paid', ...filters })}
            >
              {t('label_view_detail')}
            </Button>
          }
        >
          {t('label_summary_reconciliation', {
            count: summary.reconciliation.charges,
            amount: formatMoney(summary.reconciliation.amount),
          })}
        </Alert>
      )}

      {nothingYet && (
        <Alert severity="info" sx={{ mb: 3 }}>
          {t('label_summary_empty')}
        </Alert>
      )}

      {/* ── KPIs ──────────────────────────────────────────────────────── */}
      {(summary || summaryLoading) && (
        <Grid container spacing={{ xs: 2, md: 3 }} sx={{ mb: 3 }}>
          {KPI_CARDS.map((card) => (
            <Grid key={card.key} xs={6} md={3}>
              {kpis ? (
                <FinanceSummaryKpiCard
                  card={card}
                  kpi={kpis[card.key]}
                  href={kpiLink(card.key, filters)}
                  caption={captionOf(card.key)}
                  valueColor={valueColorOf(card.key)}
                />
              ) : (
                <FinanceSummaryKpiCardSkeleton />
              )}
            </Grid>
          ))}
        </Grid>
      )}

      {summary && (
        <>
          {/* El presupuesto es mensual: el del último mes del periodo, sin pasar del actual. */}
          {!byAccount && (
            <BudgetMonthCard
              month={(filters.to < today ? filters.to : today).slice(0, 7)}
              categoryId={filters.categoryId}
              sx={{ mb: 3 }}
            />
          )}

          <Grid container spacing={3} sx={{ mb: 3 }}>
            {/* Ingresos vs. egresos */}
            <Grid xs={12} md={6}>
              <Card sx={{ height: 1 }}>
                <CardHeader title={t('label_income_vs_expense')} />
                <Stack sx={{ p: 2 }} divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
                  <SummaryRow
                    label={t('label_payment_income')}
                    value={summary.income.payment_income}
                    href={movementsLink({ ...filters, kinds: ['charge'] })}
                    muted
                  />
                  <SummaryRow
                    label={t('label_other_income')}
                    value={summary.income.other_income}
                    href={incomesLink(filters)}
                    muted
                  />
                  <SummaryRow
                    label={t('label_total_income')}
                    value={summary.income.total_income}
                    href={movementsLink({ ...filters, kinds: ['charge', 'income'] })}
                    color="success.main"
                  />
                  <SummaryRow
                    label={t('label_total_expense')}
                    value={summary.income.expenses_paid}
                    href={movementsLink({ ...filters, kinds: ['expense'] })}
                    color="error.main"
                  />
                  <SummaryRow
                    label={t('label_net_balance')}
                    value={summary.income.net_balance}
                    href={movementsLink(filters)}
                    color={summary.income.net_balance < 0 ? 'error.main' : 'success.main'}
                    strong
                  />
                </Stack>
              </Card>
            </Grid>

            {/* Cuentas */}
            <Grid xs={12} md={6}>
              <Card sx={{ height: 1 }}>
                <CardHeader
                  title={t('label_bank_accounts')}
                  subheader={t('label_summary_cash_at', {
                    date: fDate(summary.period.to < today ? summary.period.to : today),
                  })}
                />
                <Stack sx={{ p: 2 }} divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
                  {summary.accounts.map((account) => (
                    <SummaryRow
                      key={account.id}
                      label={
                        isAccountActive(account)
                          ? account.name
                          : `${account.name} (${t('label_summary_inactive_account')})`
                      }
                      value={account.balance}
                      href={accountLink(account.id)}
                      color={account.balance < 0 ? 'error.main' : 'text.primary'}
                    />
                  ))}
                  {!summary.accounts.length && (
                    <Typography variant="body2" sx={{ color: 'text.secondary', p: 1 }}>
                      {t('label_summary_no_accounts')}
                    </Typography>
                  )}
                </Stack>
              </Card>
            </Grid>
          </Grid>

          {/* ── gráficos (fase 2) ─────────────────────────────────────── */}
          <Grid container spacing={3}>
            <Grid xs={12} lg={7}>
              <MonthlyIncomeExpenseChart
                monthly={summary.charts.monthly}
                onSelectMonth={(month) => router.push(monthLink(month, filters))}
              />
            </Grid>
            <Grid xs={12} lg={5}>
              <CashFlowChart
                monthly={summary.charts.monthly}
                bankAccountId={filters.bankAccountId}
              />
            </Grid>
            <Grid xs={12} md={6}>
              <IncomeCompositionChart
                composition={summary.charts.income_composition}
                filters={filters}
              />
            </Grid>
            <Grid xs={12} md={6}>
              <ExpenseCompositionChart
                composition={summary.charts.expense_composition}
                filters={filters}
              />
            </Grid>
            <Grid xs={12} md={7}>
              <ReceivablesAgingChart aging={summary.charts.aging} filters={filters} />
            </Grid>
            <Grid xs={12} md={5}>
              <ExpenseFunnel
                funnel={summary.charts.expense_funnel}
                filters={filters}
                period={summary.period}
                note={byAccount ? t('label_summary_funnel_account_note') : null}
              />
            </Grid>
          </Grid>
        </>
      )}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function SummaryRow({ label, value, href, color, muted, strong }) {
  const { t } = useTranslation();
  return (
    <Tooltip title={t('label_view_detail')} placement="left" arrow>
      <ButtonBase
        component={RouterLink}
        href={href}
        sx={{
          px: 1,
          py: 1.25,
          borderRadius: 1,
          justifyContent: 'space-between',
          '&:hover': { bgcolor: 'action.hover' },
        }}
      >
        <Typography
          variant={strong ? 'subtitle1' : 'body2'}
          sx={{ color: muted ? 'text.secondary' : 'text.primary', textAlign: 'left' }}
        >
          {label}
        </Typography>
        <Typography variant={strong ? 'h6' : 'subtitle2'} sx={{ color: color || 'text.primary' }}>
          {formatMoney(value)}
        </Typography>
      </ButtonBase>
    </Tooltip>
  );
}
