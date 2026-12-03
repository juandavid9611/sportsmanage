import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { useMemo, useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Tab from '@mui/material/Tab';
import Chip from '@mui/material/Chip';
import Tabs from '@mui/material/Tabs';
import Card from '@mui/material/Card';
import Table from '@mui/material/Table';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import TableBody from '@mui/material/TableBody';
import { useTheme } from '@mui/material/styles';
import LoadingButton from '@mui/lab/LoadingButton';
import InputAdornment from '@mui/material/InputAdornment';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { useSetState } from 'src/hooks/use-set-state';

import { sumBy } from 'src/utils/helper';
import { fDate } from 'src/utils/format-time';

import { varAlpha } from 'src/theme/styles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { deleteExpense, useGetExpenses, approveExpense } from 'src/actions/expenses';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';
import {
  useTable,
  emptyRows,
  rowInPage,
  TableNoData,
  getComparator,
  TableEmptyRows,
  TableHeadCustom,
  TablePaginationCustom,
} from 'src/components/table';

import { useClubFinance } from '../use-club-finance';
import { ExpenseTableRow } from '../expense-table-row';
import { InvoiceAnalytic } from '../../invoice/invoice-analytic';
import { getApproveErrorMessage } from '../expense-approve-error';
import { FinanceCategoryFilter } from '../finance-category-filter';
import { ALL_CATEGORIES, filterByCategory } from '../club-finance';
import { parseExpenseListParams } from '../finance-summary-params';
import { ExpenseMarkPaidDialog } from '../expense-mark-paid-dialog';

// ----------------------------------------------------------------------

const STATUS_TABS = [
  { value: 'all', color: 'default' },
  { value: 'pendiente', color: 'warning' },
  { value: 'aprobado', color: 'info' },
  { value: 'rechazado', color: 'error' },
  { value: 'pagado', color: 'success' },
];

function get_table_head(t) {
  return [
    { id: 'detail', label: t('label_expense_detail') },
    { id: 'category_name', label: t('label_finance_category') },
    { id: 'beneficiary_name', label: t('label_beneficiary') },
    { id: 'expense_date', label: t('label_expense_date') },
    { id: 'total_amount', label: t('label_total_amount'), align: 'right' },
    { id: 'balance', label: t('label_pending_balance'), align: 'right' },
    { id: 'account_name', label: t('label_account') },
    { id: 'status', label: t('label_status') },
    { id: '', width: 88 },
  ];
}

export function ExpenseListView() {
  const { t } = useTranslation();
  const theme = useTheme();
  const table = useTable({ defaultOrderBy: 'expense_date' });
  // Egresos de todo el club: no cambian al cambiar de categoría; "Categoría" es un filtro en pantalla.
  const { isFinanceAdmin: isAdmin, categories, categoryNameOf } = useClubFinance();

  const { expenses: allExpenses, expensesLoading, expensesError } = useGetExpenses();
  const { bankAccounts } = useGetBankAccounts();
  // Filtros iniciales desde la URL (?estado=&desde=&hasta=&categoria=&cuenta=), p. ej. desde el Resumen financiero.
  const [searchParams] = useSearchParams();
  const [initial] = useState(() => parseExpenseListParams(searchParams));
  const [categoryId, setCategoryId] = useState(initial.categoryId);
  const [dateRange, setDateRange] = useState(
    initial.from ? { from: initial.from, to: initial.to } : null
  );
  // ?tipo=<categoría de gasto> (p. ej. desde la composición de egresos del Resumen financiero).
  const [expenseType, setExpenseType] = useState(
    initial.expenseType !== 'all' ? initial.expenseType : null
  );
  // Las tarjetas y pestañas cuentan solo la categoría filtrada ("Todas" = el club entero).
  const expenses = useMemo(
    () =>
      filterByCategory(allExpenses, categoryId).filter(
        (expense) =>
          (!dateRange ||
            (expense.expense_date >= dateRange.from && expense.expense_date <= dateRange.to)) &&
          (!expenseType || (expense.category || 'Otros') === expenseType)
      ),
    [allExpenses, categoryId, dateRange, expenseType]
  );

  const [deleteTarget, setDeleteTarget] = useState(null);
  const [approveTarget, setApproveTarget] = useState(null);
  const [approving, setApproving] = useState(false);
  const [markPaidTarget, setMarkPaidTarget] = useState(null);

  // Nombre de la cuenta y de la categoría en cada fila (también sirven para ordenar por esas columnas).
  const expensesWithAccount = useMemo(() => {
    const names = Object.fromEntries(bankAccounts.map((account) => [account.id, account.name]));
    return expenses.map((expense) => ({
      ...expense,
      account_name: names[expense.account_id] || '',
      category_name: categoryNameOf(expense.workspace_id),
    }));
  }, [expenses, bankAccounts, categoryNameOf]);

  const filters = useSetState({
    query: '',
    status: initial.status,
    account_id: initial.accountId,
  });

  useEffect(() => {
    table.onResetPage();
  }, [filters.state.query, filters.state.status, filters.state.account_id, categoryId, dateRange]); // eslint-disable-line react-hooks/exhaustive-deps

  const dataFiltered = applyFilter({ inputData: expensesWithAccount, filters: filters.state });

  const dataInPage = rowInPage(
    dataFiltered.sort(getComparator(table.order, table.orderBy)),
    table.page,
    table.rowsPerPage
  );

  const canReset =
    !!filters.state.query ||
    filters.state.status !== 'all' ||
    filters.state.account_id !== 'all' ||
    categoryId !== ALL_CATEGORIES ||
    !!dateRange ||
    !!expenseType;

  const notFound = !dataFiltered.length;

  const getExpenseLength = (status) => expenses.filter((item) => item.status === status).length;

  const getTotalAmount = (status) =>
    sumBy(
      expenses.filter((item) => item.status === status),
      (expense) => expense.total_amount
    );

  const getPercentByStatus = (status) =>
    expenses.length ? (getExpenseLength(status) / expenses.length) * 100 : 0;

  const handleFilterStatus = useCallback(
    (event, newValue) => {
      filters.setState({ status: newValue });
    },
    [filters]
  );

  // Misma acción que el detalle (approveExpense). Un 409 (otro admin ya lo decidió) se explica traducido.
  const handleApprove = useCallback(async () => {
    setApproving(true);
    try {
      await approveExpense(approveTarget.id);
      toast.success(t('label_expense_approved'));
    } catch (error) {
      toast.error(getApproveErrorMessage(error, t));
    } finally {
      setApproving(false);
      setApproveTarget(null);
    }
  }, [approveTarget, t]);

  const handleDelete = useCallback(async () => {
    try {
      await deleteExpense(deleteTarget.id);
      toast.success(t('delete_success'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setDeleteTarget(null);
    }
  }, [deleteTarget, t]);

  if (expensesLoading) return <LoadingScreen />;

  if (expensesError) {
    return (
      <DashboardContent>
        <EmptyContent filled title={t('label_finanzas_load_error')} sx={{ py: 10 }} />
      </DashboardContent>
    );
  }

  return (
    <>
      <DashboardContent>
        <CustomBreadcrumbs
          heading={t('label_expenses')}
          links={[
            { name: t('label_dashboard'), href: paths.dashboard.root },
            { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
            { name: t('list') },
          ]}
          action={
            <Button
              component={RouterLink}
              href={paths.dashboard.finanzas.new}
              variant="contained"
              startIcon={<Iconify icon="mingcute:add-line" />}
            >
              {t('label_add_expense')}
            </Button>
          }
          sx={{ mb: { xs: 3, md: 5 } }}
        />

        <Card sx={{ mb: { xs: 3, md: 5 } }}>
          <Scrollbar sx={{ minHeight: 108 }}>
            <Stack
              direction="row"
              divider={<Divider orientation="vertical" flexItem sx={{ borderStyle: 'dashed' }} />}
              sx={{ py: 2 }}
            >
              <InvoiceAnalytic
                title={t('total')}
                total={expenses.length}
                percent={100}
                price={sumBy(expenses, (expense) => expense.total_amount)}
                icon="solar:wallet-money-bold-duotone"
                color={theme.vars.palette.info.main}
                unitLabel={t('label_expenses')}
              />

              <InvoiceAnalytic
                title={t('label_status_pendiente')}
                total={getExpenseLength('pendiente')}
                percent={getPercentByStatus('pendiente')}
                price={getTotalAmount('pendiente')}
                icon="solar:sort-by-time-bold-duotone"
                color={theme.vars.palette.warning.main}
                unitLabel={t('label_expenses')}
              />

              <InvoiceAnalytic
                title={t('label_status_aprobado')}
                total={getExpenseLength('aprobado')}
                percent={getPercentByStatus('aprobado')}
                price={getTotalAmount('aprobado')}
                icon="solar:shield-check-bold-duotone"
                color={theme.vars.palette.info.main}
                unitLabel={t('label_expenses')}
              />

              <InvoiceAnalytic
                title={t('label_status_pagado')}
                total={getExpenseLength('pagado')}
                percent={getPercentByStatus('pagado')}
                price={getTotalAmount('pagado')}
                icon="solar:file-check-bold-duotone"
                color={theme.vars.palette.success.main}
                unitLabel={t('label_expenses')}
              />
            </Stack>
          </Scrollbar>
        </Card>

        <Card>
          <Tabs
            value={filters.state.status}
            onChange={handleFilterStatus}
            sx={{
              px: 2.5,
              boxShadow: `inset 0 -2px 0 0 ${varAlpha(theme.vars.palette.grey['500Channel'], 0.08)}`,
            }}
          >
            {STATUS_TABS.map((tab) => (
              <Tab
                key={tab.value}
                value={tab.value}
                label={tab.value === 'all' ? t('all') : t(`label_status_${tab.value}`)}
                iconPosition="end"
                icon={
                  <Label
                    variant={
                      ((tab.value === 'all' || tab.value === filters.state.status) && 'filled') ||
                      'soft'
                    }
                    color={tab.color}
                  >
                    {tab.value === 'all' ? expenses.length : getExpenseLength(tab.value)}
                  </Label>
                }
              />
            ))}
          </Tabs>

          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={2}
            sx={{ p: 2.5 }}
          >
            <TextField
              value={filters.state.query}
              onChange={(event) => filters.setState({ query: event.target.value })}
              placeholder={t('label_search_expense_placeholder')}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <Iconify icon="eva:search-fill" sx={{ color: 'text.disabled' }} />
                  </InputAdornment>
                ),
              }}
              sx={{ flex: 1 }}
            />

            <FinanceCategoryFilter
              value={categoryId}
              onChange={setCategoryId}
              categories={categories}
              size="medium"
              sx={{ minWidth: 200 }}
            />

            <TextField
              select
              value={filters.state.account_id}
              onChange={(event) => filters.setState({ account_id: event.target.value })}
              label={t('label_account')}
              sx={{ minWidth: 200 }}
            >
              <MenuItem value="all">{t('all')}</MenuItem>
              {bankAccounts.map((account) => (
                <MenuItem key={account.id} value={account.id}>
                  {account.name}
                </MenuItem>
              ))}
            </TextField>

            {expenseType && (
              <Chip
                variant="soft"
                color="info"
                label={`${t('label_summary_expense_type')}: ${expenseType}`}
                onDelete={() => setExpenseType(null)}
                sx={{ alignSelf: 'center' }}
              />
            )}

            {dateRange && (
              <Chip
                variant="soft"
                color="info"
                label={`${t('label_expense_date')}: ${fDate(dateRange.from)} – ${fDate(dateRange.to)}`}
                onDelete={() => setDateRange(null)}
                sx={{ alignSelf: 'center' }}
              />
            )}

            {canReset && (
              <Button
                color="error"
                startIcon={<Iconify icon="solar:trash-bin-trash-bold" />}
                onClick={() => {
                  filters.setState({ query: '', status: 'all', account_id: 'all' });
                  setCategoryId(ALL_CATEGORIES);
                  setDateRange(null);
                  setExpenseType(null);
                }}
              >
                {t('clear')}
              </Button>
            )}
          </Stack>

          <Box sx={{ position: 'relative' }}>
            <Scrollbar sx={{ minHeight: 444 }}>
              <Table size={table.dense ? 'small' : 'medium'} sx={{ minWidth: 1080 }}>
                <TableHeadCustom
                  order={table.order}
                  orderBy={table.orderBy}
                  headLabel={get_table_head(t)}
                  rowCount={dataFiltered.length}
                  onSort={table.onSort}
                />

                <TableBody>
                  {dataInPage.map((row) => (
                    <ExpenseTableRow
                      key={row.id}
                      expense={row}
                      accountName={row.account_name}
                      categoryLabel={row.category_name}
                      isAdmin={isAdmin}
                      detailsHref={paths.dashboard.finanzas.details(row.id)}
                      editHref={paths.dashboard.finanzas.edit(row.id)}
                      onDelete={() => setDeleteTarget(row)}
                      onApprove={() => setApproveTarget(row)}
                      onMarkPaid={() => setMarkPaidTarget(row)}
                    />
                  ))}

                  <TableEmptyRows
                    height={table.dense ? 56 : 56 + 20}
                    emptyRows={emptyRows(table.page, table.rowsPerPage, dataFiltered.length)}
                  />

                  <TableNoData notFound={notFound} />
                </TableBody>
              </Table>
            </Scrollbar>
          </Box>

          <TablePaginationCustom
            page={table.page}
            dense={table.dense}
            count={dataFiltered.length}
            rowsPerPage={table.rowsPerPage}
            onPageChange={table.onChangePage}
            onChangeDense={table.onChangeDense}
            onRowsPerPageChange={table.onChangeRowsPerPage}
          />
        </Card>
      </DashboardContent>

      <ConfirmDialog
        open={!!approveTarget}
        onClose={() => setApproveTarget(null)}
        title={t('label_approve')}
        content={t('label_confirm_approve_expense')}
        action={
          <LoadingButton variant="contained" loading={approving} onClick={handleApprove}>
            {t('label_approve')}
          </LoadingButton>
        }
      />

      {markPaidTarget && (
        <ExpenseMarkPaidDialog
          open
          onClose={() => setMarkPaidTarget(null)}
          expense={markPaidTarget}
        />
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        title={t('delete')}
        content={deleteTarget?.detail}
        action={
          <Button variant="contained" color="error" onClick={handleDelete}>
            {t('delete')}
          </Button>
        }
      />
    </>
  );
}

function applyFilter({ inputData, filters }) {
  const { query, status, account_id: accountId } = filters;

  let data = [...inputData];

  if (query) {
    const lowerQuery = query.toLowerCase();
    data = data.filter(
      (expense) =>
        expense.detail?.toLowerCase().includes(lowerQuery) ||
        expense.beneficiary_name?.toLowerCase().includes(lowerQuery) ||
        expense.category?.toLowerCase().includes(lowerQuery)
    );
  }

  if (status !== 'all') {
    data = data.filter((expense) => expense.status === status);
  }

  if (accountId !== 'all') {
    data = data.filter((expense) => expense.account_id === accountId);
  }

  return data;
}
