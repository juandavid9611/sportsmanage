import dayjs from 'dayjs';
import { useMemo, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import MenuItem from '@mui/material/MenuItem';
import Checkbox from '@mui/material/Checkbox';
import TableRow from '@mui/material/TableRow';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import TableContainer from '@mui/material/TableContainer';
import LinearProgress from '@mui/material/LinearProgress';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useGetFinanceMovements } from 'src/actions/finance-movements';

import { Label } from 'src/components/label';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';
import {
  useTable,
  TableNoData,
  TableHeadCustom,
  TablePaginationCustom,
} from 'src/components/table';

import { useClubFinance } from '../use-club-finance';
import { formatMoney } from '../finance-summary-kpis';
import { incomeItemLabel } from '../finance-summary-charts-logic';
import { FinanceCategoryFilter } from '../finance-category-filter';
import {
  ALL,
  clubToday,
  movementsLink,
  movementsQuery,
  parseMovementsParams,
} from '../finance-summary-params';

// ----------------------------------------------------------------------
// Finanzas > Movimientos: la plata que entró (cobros abonados a una cuenta, otros ingresos) o salió (pagos de
// egresos) por el día en que se movió. Son las filas que suma el Resumen financiero, así sus números y esta lista
// coinciden. Filtros en la URL (?tipo=cobros,ingresos,egresos&clase=&desde=&hasta=&categoria=&cuenta=).

// Tipos de movimiento: selección múltiple (ninguno = todos), así cualquier combinación de la URL se ve tal cual se
// filtra.
const KINDS = ['charge', 'income', 'expense'];
const KIND_COLOR = { charge: 'success', income: 'info', expense: 'error' };

const TABLE_HEAD = [
  { id: 'date', label: 'label_income_date' },
  { id: 'kind', label: 'label_movements_kind' },
  { id: 'detail', label: 'label_income_detail' },
  { id: 'type', label: 'label_movements_type' },
  { id: 'account', label: 'label_income_account' },
  { id: 'amount', label: 'label_income_amount', align: 'right' },
];

export function FinanceMovementsView() {
  const { t } = useTranslation();
  const table = useTable({ defaultRowsPerPage: 25 });
  const { categories, categoryNameOf } = useClubFinance();
  const { bankAccounts } = useGetBankAccounts();

  const [searchParams, setSearchParams] = useSearchParams();
  const today = clubToday();
  const filters = useMemo(() => parseMovementsParams(searchParams, today), [searchParams, today]);

  const setFilters = useCallback(
    (patch) => {
      const link = movementsLink({ ...filters, ...patch });
      setSearchParams(new URL(`http://x${link}`).searchParams, { replace: true });
      table.onResetPage();
    },
    [filters, setSearchParams, table]
  );

  const handleDate = (field) => (value) => {
    if (!value || !dayjs(value).isValid()) return;
    const range = {
      from: filters.from,
      to: filters.to,
      [field]: dayjs(value).format('YYYY-MM-DD'),
    };
    if (range.from <= range.to) setFilters(range);
  };

  const { movements, totals, truncated, movementsLoading, movementsError, movementsValidating } =
    useGetFinanceMovements(movementsQuery(filters));

  const typeLabel = (row) => {
    if (row.kind === 'charge') return incomeItemLabel({ source: 'charge', key: row.type }, t);
    return row.type;
  };

  const detailHref = (row) => {
    if (row.kind === 'charge' && row.payment_request_id) {
      return paths.dashboard.admin.invoice.edit(row.payment_request_id);
    }
    if (row.kind === 'expense' && row.expense_id)
      return paths.dashboard.finanzas.details(row.expense_id);
    if (row.kind === 'income') return paths.dashboard.finanzas.incomes;
    return null;
  };

  if (movementsLoading && !movements.length && !movementsError) return <LoadingScreen />;

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_movements')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_movements') },
        ]}
        sx={{ mb: 3 }}
      />

      <Card sx={{ p: 2.5, mb: 3, position: 'relative' }}>
        {movementsValidating && (
          <LinearProgress sx={{ position: 'absolute', top: 0, left: 0, right: 0, height: 2 }} />
        )}
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 2 }} alignItems="center">
          <TextField
            select
            size="small"
            label={t('label_movements_kind')}
            value={filters.kinds}
            onChange={(event) => {
              const { value } = event.target;
              const kinds = (typeof value === 'string' ? value.split(',') : value).filter(Boolean);
              setFilters({ kinds: kinds.length === KINDS.length ? [] : kinds, type: null });
            }}
            SelectProps={{
              multiple: true,
              displayEmpty: true,
              renderValue: (selected) =>
                selected.length
                  ? selected.map((kind) => t(`label_movements_kind_${kind}`)).join(', ')
                  : t('label_movements_kind_all'),
            }}
            InputLabelProps={{ shrink: true }}
            sx={{ minWidth: 200 }}
          >
            {KINDS.map((kind) => (
              <MenuItem key={kind} value={kind}>
                <Checkbox
                  size="small"
                  checked={filters.kinds.includes(kind)}
                  sx={{ p: 0.5, mr: 1 }}
                />
                {t(`label_movements_kind_${kind}`)}
              </MenuItem>
            ))}
          </TextField>

          <DatePicker
            label={t('label_summary_from')}
            value={dayjs(filters.from)}
            maxDate={dayjs(filters.to)}
            onChange={handleDate('from')}
            slotProps={{ textField: { size: 'small', sx: { width: 170 } } }}
          />
          <DatePicker
            label={t('label_summary_to')}
            value={dayjs(filters.to)}
            minDate={dayjs(filters.from)}
            onChange={handleDate('to')}
            slotProps={{ textField: { size: 'small', sx: { width: 170 } } }}
          />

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

          {filters.type && (
            <Chip
              variant="soft"
              color="info"
              label={`${t('label_movements_type')}: ${filters.type}`}
              onDelete={() => setFilters({ type: null })}
            />
          )}
        </Stack>
      </Card>

      {movementsError ? (
        <EmptyContent
          filled
          title={t('label_finanzas_load_error')}
          description={movementsError.message}
          sx={{ py: 10 }}
        />
      ) : (
        <>
          {truncated && (
            <Alert severity="info" sx={{ mb: 3 }}>
              {t('label_movements_truncated', {
                shown: movements.length.toLocaleString('es-CO'),
                count: (totals?.count || 0).toLocaleString('es-CO'),
              })}
            </Alert>
          )}

          <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 2, mb: 3 }}>
            {[
              { key: 'in', label: 'label_movements_in', color: 'success.main' },
              { key: 'out', label: 'label_movements_out', color: 'error.main' },
              { key: 'net', label: 'label_net_balance', color: 'text.primary' },
            ].map((item) => (
              <Card key={item.key} sx={{ p: 2, flex: '1 1 180px' }}>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t(item.label)}
                </Typography>
                <Typography variant="h5" sx={{ color: item.color }}>
                  {formatMoney(totals?.[item.key] || 0)}
                </Typography>
              </Card>
            ))}
          </Stack>

          <Card>
            <TableContainer sx={{ position: 'relative', overflow: 'unset' }}>
              <Box sx={{ overflowX: 'auto' }}>
                <Table size="medium" sx={{ minWidth: 820 }}>
                  <TableHeadCustom
                    headLabel={TABLE_HEAD.map((cell) => ({ ...cell, label: t(cell.label) }))}
                    rowCount={movements.length}
                  />
                  <TableBody>
                    {movements
                      .slice(
                        table.page * table.rowsPerPage,
                        table.page * table.rowsPerPage + table.rowsPerPage
                      )
                      .map((row) => {
                        const href = detailHref(row);
                        const out = row.kind === 'expense';
                        return (
                          <TableRow
                            key={`${row.kind}-${row.id}`}
                            hover
                            component={href ? RouterLink : 'tr'}
                            href={href || undefined}
                            sx={{ textDecoration: 'none', cursor: href ? 'pointer' : 'default' }}
                          >
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{fDate(row.date)}</TableCell>
                            <TableCell>
                              <Label variant="soft" color={KIND_COLOR[row.kind]}>
                                {t(`label_movements_kind_${row.kind}`)}
                              </Label>
                            </TableCell>
                            <TableCell>
                              <Typography variant="subtitle2">{row.detail || '—'}</Typography>
                              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                                {[row.person, categoryNameOf(row.workspace_id)]
                                  .filter(Boolean)
                                  .join(' · ')}
                              </Typography>
                            </TableCell>
                            <TableCell>{typeLabel(row)}</TableCell>
                            <TableCell>{row.bank_name || '—'}</TableCell>
                            <TableCell align="right">
                              <Typography
                                variant="subtitle2"
                                sx={{
                                  color: out ? 'error.main' : 'success.main',
                                  whiteSpace: 'nowrap',
                                }}
                              >
                                {out ? formatMoney(-row.amount) : `+${formatMoney(row.amount)}`}
                              </Typography>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    <TableNoData notFound={!movements.length} sx={{ py: 6 }} />
                  </TableBody>
                </Table>
              </Box>
            </TableContainer>

            <TablePaginationCustom
              page={table.page}
              dense={table.dense}
              count={movements.length}
              rowsPerPage={table.rowsPerPage}
              onPageChange={table.onChangePage}
              onRowsPerPageChange={table.onChangeRowsPerPage}
            />
          </Card>
        </>
      )}
    </DashboardContent>
  );
}
