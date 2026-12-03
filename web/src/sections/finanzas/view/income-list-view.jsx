import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { useMemo, useState, useCallback } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import Button from '@mui/material/Button';
import Switch from '@mui/material/Switch';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TableRow from '@mui/material/TableRow';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import TableContainer from '@mui/material/TableContainer';
import FormControlLabel from '@mui/material/FormControlLabel';

import { paths } from 'src/routes/paths';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';
import { isAccountActive } from 'src/utils/bank-account';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { voidIncome, useGetIncomes } from 'src/actions/incomes';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';
import {
  useTable,
  TableNoData,
  TableHeadCustom,
  TablePaginationCustom,
} from 'src/components/table';

import { useClubFinance } from '../use-club-finance';
import { IncomeNewEditDialog } from '../income-new-edit-dialog';
import { parseIncomeListParams } from '../finance-summary-params';
import { FinanceCategoryFilter } from '../finance-category-filter';
import { incomeMonths, filterIncomes, summarizeIncomes, INCOME_CATEGORIES } from '../income-logic';

// ----------------------------------------------------------------------
// Finanzas > Ingresos: la plata que entra a las cuentas fuera de los cobros (patrocinios,
// donaciones, rifas, eventos...). Cada ingreso suma al saldo de su cuenta. Anular no borra: el
// ingreso queda guardado (se ve con "Ver anulados") pero deja de contar.

const TABLE_HEAD = [
  { id: 'date', label: 'label_income_date' },
  { id: 'detail', label: 'label_income_detail' },
  { id: 'category', label: 'label_income_category' },
  { id: 'account', label: 'label_income_account' },
  { id: 'amount', label: 'label_income_amount', align: 'right' },
  { id: '', width: 96 },
];

export function IncomeListView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  const table = useTable({ defaultRowsPerPage: 25 });
  const { categories, categoryNameOf } = useClubFinance();

  // Filtros iniciales desde la URL (?desde=&hasta=&tipo=&cuenta=&categoria=), p. ej. desde el Resumen financiero.
  const [searchParams] = useSearchParams();
  const [initial] = useState(() => parseIncomeListParams(searchParams, INCOME_CATEGORIES));

  const [showVoided, setShowVoided] = useState(false);
  const [month, setMonth] = useState('all');
  const [dateRange, setDateRange] = useState(
    initial.from ? { from: initial.from, to: initial.to } : null
  );
  const [category, setCategory] = useState(initial.category);
  const [bankAccountId, setBankAccountId] = useState(initial.bankAccountId);
  const [workspaceId, setWorkspaceId] = useState(initial.workspaceId);
  const [dialog, setDialog] = useState(null); // { income } | { income: null } (nuevo)
  const [voidTarget, setVoidTarget] = useState(null);

  // Siempre con los anulados y se filtran en pantalla: cambiar "Ver anulados" no recarga la página (ni cierra un
  // diálogo abierto).
  const {
    incomes: allIncomes,
    incomesLoading,
    incomesError,
  } = useGetIncomes({ includeVoided: true });
  const incomes = useMemo(
    () => (showVoided ? allIncomes : allIncomes.filter((income) => !income.voided)),
    [allIncomes, showVoided]
  );
  const { bankAccounts, bankAccountsLoading, bankAccountsError } = useGetBankAccounts();

  const accountName = useCallback(
    (id) => bankAccounts.find((account) => account.id === id)?.name || '—',
    [bankAccounts]
  );

  const months = useMemo(() => incomeMonths(incomes), [incomes]);
  const rows = useMemo(
    () =>
      filterIncomes(incomes, {
        month,
        category,
        bankAccountId,
        workspaceId,
        from: dateRange?.from,
        to: dateRange?.to,
      }),
    [incomes, month, category, bankAccountId, workspaceId, dateRange]
  );
  const summary = useMemo(() => summarizeIncomes(rows), [rows]);

  const handleChangeFilter = (setter) => (value) => {
    table.onResetPage();
    setter(value);
  };

  const handleVoid = useCallback(async () => {
    try {
      await voidIncome(voidTarget.id);
      toast.success(t('label_income_voided'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setVoidTarget(null);
    }
  }, [voidTarget, t]);

  if (incomesLoading || bankAccountsLoading) return <LoadingScreen />;

  if (incomesError || bankAccountsError) {
    return (
      <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
        <EmptyContent filled title={t('label_finanzas_load_error')} sx={{ py: 10 }} />
      </DashboardContent>
    );
  }

  const noAccounts = !bankAccounts.some(isAccountActive);

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_incomes')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_incomes') },
        ]}
        action={
          <Tooltip title={noAccounts ? t('label_income_needs_account') : ''}>
            <span>
              <Button
                variant="contained"
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() => setDialog({ income: null })}
                disabled={noAccounts}
              >
                {t('label_add_income')}
              </Button>
            </span>
          </Tooltip>
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <Card sx={{ p: 3, mb: 3 }}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={3} alignItems={{ md: 'center' }}>
          <Box sx={{ minWidth: 200 }}>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('label_income_total')}
            </Typography>
            <Typography variant="h4" sx={{ color: 'success.main' }}>
              {fCurrency(summary.total) || '$0'}
            </Typography>
            <Typography variant="caption" sx={{ color: 'text.disabled' }}>
              {t('label_income_count', { count: summary.count })}
            </Typography>
          </Box>

          <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
            {summary.byCategory.map((item) => (
              <Chip
                key={item.category}
                variant="soft"
                color="success"
                label={`${item.category}: ${fCurrency(item.total)}`}
                onClick={() => handleChangeFilter(setCategory)(item.category)}
              />
            ))}
          </Stack>
        </Stack>
      </Card>

      <Card>
        <Stack
          spacing={2}
          direction={{ xs: 'column', md: 'row' }}
          alignItems={{ md: 'center' }}
          sx={{ p: 2.5 }}
        >
          <TextField
            select
            size="small"
            label={t('label_income_month')}
            value={month}
            onChange={(event) => handleChangeFilter(setMonth)(event.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="all">{t('label_income_all_months')}</MenuItem>
            {months.map((value) => (
              <MenuItem key={value} value={value} sx={{ textTransform: 'capitalize' }}>
                {fDate(`${value}-01`, 'MMMM YYYY')}
              </MenuItem>
            ))}
          </TextField>

          <TextField
            select
            size="small"
            label={t('label_income_category')}
            value={category}
            onChange={(event) => handleChangeFilter(setCategory)(event.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="all">{t('label_income_all_categories')}</MenuItem>
            {INCOME_CATEGORIES.map((value) => (
              <MenuItem key={value} value={value}>
                {value}
              </MenuItem>
            ))}
          </TextField>

          <TextField
            select
            size="small"
            label={t('label_income_account')}
            value={bankAccountId}
            onChange={(event) => handleChangeFilter(setBankAccountId)(event.target.value)}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="all">{t('label_income_all_accounts')}</MenuItem>
            {bankAccounts.map((account) => (
              <MenuItem key={account.id} value={account.id}>
                {account.name}
              </MenuItem>
            ))}
          </TextField>

          <FinanceCategoryFilter
            value={workspaceId}
            onChange={handleChangeFilter(setWorkspaceId)}
            categories={categories}
          />

          {dateRange && (
            <Chip
              variant="soft"
              color="info"
              label={`${t('label_income_date')}: ${fDate(dateRange.from)} – ${fDate(dateRange.to)}`}
              onDelete={() => handleChangeFilter(setDateRange)(null)}
            />
          )}

          <Box sx={{ flexGrow: 1 }} />

          <FormControlLabel
            control={
              <Switch
                checked={showVoided}
                onChange={(event) => setShowVoided(event.target.checked)}
              />
            }
            label={t('label_income_show_voided')}
          />
        </Stack>

        <TableContainer sx={{ position: 'relative', overflow: 'unset' }}>
          <Table size="medium" sx={{ minWidth: 760 }}>
            <TableHeadCustom
              headLabel={TABLE_HEAD.map((cell) => ({
                ...cell,
                label: cell.label ? t(cell.label) : '',
              }))}
              rowCount={rows.length}
            />

            <TableBody>
              {rows
                .slice(
                  table.page * table.rowsPerPage,
                  table.page * table.rowsPerPage + table.rowsPerPage
                )
                .map((income) => (
                  <TableRow key={income.id} hover sx={{ opacity: income.voided ? 0.55 : 1 }}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fDate(income.date)}</TableCell>

                    <TableCell>
                      <Typography variant="subtitle2">{income.detail}</Typography>
                      {(income.workspace_id || income.voided) && (
                        <Stack direction="row" spacing={1} sx={{ mt: 0.5 }}>
                          {income.workspace_id && (
                            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                              {categoryNameOf(income.workspace_id)}
                            </Typography>
                          )}
                          {income.voided && (
                            <Label variant="soft" color="error">
                              {t('label_income_voided_tag')}
                            </Label>
                          )}
                        </Stack>
                      )}
                    </TableCell>

                    <TableCell>
                      <Label variant="soft" color="success">
                        {income.category}
                      </Label>
                    </TableCell>

                    <TableCell>{accountName(income.bank_account_id)}</TableCell>

                    <TableCell align="right">
                      <Typography
                        variant="subtitle2"
                        sx={{
                          color: income.voided ? 'text.disabled' : 'success.main',
                          textDecoration: income.voided ? 'line-through' : 'none',
                        }}
                      >
                        {fCurrency(income.amount)}
                      </Typography>
                    </TableCell>

                    <TableCell align="right">
                      {!income.voided && (
                        <Stack direction="row" justifyContent="flex-end">
                          <IconButton onClick={() => setDialog({ income })}>
                            <Iconify icon="solar:pen-bold" />
                          </IconButton>
                          <IconButton color="error" onClick={() => setVoidTarget(income)}>
                            <Iconify icon="solar:close-circle-bold" />
                          </IconButton>
                        </Stack>
                      )}
                    </TableCell>
                  </TableRow>
                ))}

              <TableNoData notFound={!rows.length} sx={{ py: 6 }} />
            </TableBody>
          </Table>
        </TableContainer>

        <TablePaginationCustom
          page={table.page}
          dense={table.dense}
          count={rows.length}
          rowsPerPage={table.rowsPerPage}
          onPageChange={table.onChangePage}
          onRowsPerPageChange={table.onChangeRowsPerPage}
        />
      </Card>

      {dialog && (
        <IncomeNewEditDialog
          open
          currentIncome={dialog.income}
          bankAccounts={bankAccounts}
          onClose={() => setDialog(null)}
        />
      )}

      <ConfirmDialog
        open={!!voidTarget}
        onClose={() => setVoidTarget(null)}
        title={t('label_void_income')}
        content={
          voidTarget
            ? t('label_void_income_confirm', {
                detail: voidTarget.detail,
                amount: fCurrency(voidTarget.amount),
              })
            : ''
        }
        action={
          <Button variant="contained" color="error" onClick={handleVoid}>
            {t('label_void_income')}
          </Button>
        }
      />
    </DashboardContent>
  );
}
