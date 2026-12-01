import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { useRef, useMemo, useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Table from '@mui/material/Table';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TableBody from '@mui/material/TableBody';
import { useTheme } from '@mui/material/styles';
import IconButton from '@mui/material/IconButton';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { useBoolean } from 'src/hooks/use-boolean';
import { useSetState } from 'src/hooks/use-set-state';

import { todayIso } from 'src/utils/excel-download';
import { sumBy, includesText } from 'src/utils/helper';
import { fIsAfter, fIsBetween } from 'src/utils/format-time';
import { getRemainingAmount } from 'src/utils/payment-request';

import { varAlpha } from 'src/theme/styles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  deletePaymentRequest,
  useGetPaymentRequests,
  useGetClubPaymentRequests,
} from 'src/actions/paymentRequest';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';
import {
  useTable,
  emptyRows,
  rowInPage,
  TableNoData,
  getComparator,
  TableEmptyRows,
  TableHeadCustom,
  TableSelectedAction,
  TablePaginationCustom,
} from 'src/components/table';

import { InvoiceAnalytic } from '../invoice-analytic';
import { InvoiceTableRow } from '../invoice-table-row';
import { downloadInvoicesExcel } from '../invoice-export';
import { InvoiceReviewDrawer } from '../invoice-review-drawer';
import { InvoiceTableToolbar } from '../invoice-table-toolbar';
import { useClubFinance } from '../../finanzas/use-club-finance';
import { InvoiceTableFiltersResult } from '../invoice-table-filters-result';
import {
  ALL,
  chargeRangeDate,
  parseChargeScopeParams,
} from '../../finanzas/finance-summary-params';
import {
  clampPage,
  mergeListParams,
  parseListParams,
  getUrlWriteDelay,
  countPendingReview,
  paymentTypeOptions,
  matchesPaymentType,
  listParamsSignature,
  getExternalListState,
  getNextPendingReviewId,
} from '../invoice-list-params';

// ----------------------------------------------------------------------

function get_table_head(t) {
  return [
    { id: '', width: 88 },
    { id: 'paymentRequestNumber', label: t('user') },
    { id: 'price', label: t('amount') },
    { id: 'status', label: t('status') },
    { id: 'concept', label: t('concept') },
    { id: 'dueDate', label: t('due') },
    { id: '', width: 88 },
  ];
}

const DEFAULT_FILTERS = {
  name: '',
  service: [],
  category: [],
  status: 'all',
  startDate: null,
  endDate: null,
};

// La URL guarda las fechas como YYYY-MM-DD; el filtro las usa como dayjs.
const toDate = (text) => (text ? dayjs(text) : null);
const toIsoDate = (date) =>
  date && dayjs(date).isValid() ? dayjs(date).format('YYYY-MM-DD') : null;

// ----------------------------------------------------------------------

export function InvoiceListView() {
  const { t } = useTranslation();

  const theme = useTheme();

  const router = useRouter();

  // Filtros, orden, página y cobro abierto en el panel viven en la URL: se leen al cargar y se escriben
  // (replace) al cambiar, así recargar o volver desde un cobro deja la lista igual. Si la URL cambia por
  // otro lado (atrás/adelante, el menú "Cobros" sin query) el estado se vuelve a leer de ella (más abajo).
  const [searchParams, setSearchParams] = useSearchParams();
  const [initial] = useState(() => parseListParams(searchParams));

  const table = useTable({
    defaultOrderBy: initial.orderBy,
    defaultOrder: initial.order,
    defaultRowsPerPage: initial.rowsPerPage,
    defaultCurrentPage: initial.page,
  });

  const [reviewId, setReviewId] = useState(initial.reviewId);

  const confirm = useBoolean();

  const [tableData, setTableData] = useState([]);

  const { selectedWorkspace } = useWorkspace();

  // ?categoria=<id|todas> (desde el Resumen financiero): cobros de todo el club o de esa categoría, no solo los de
  // la categoría en la que está parado el usuario; ?fecha=vencimiento filtra el rango por vencimiento.
  const chargeScope = useMemo(() => parseChargeScopeParams(searchParams), [searchParams]);
  const { categoryNameOf } = useClubFinance();
  const workspaceRequests = useGetPaymentRequests(chargeScope.scope ? null : selectedWorkspace?.id);
  const clubRequests = useGetClubPaymentRequests(!!chargeScope.scope);
  const paymentRequestsLoading = chargeScope.scope
    ? clubRequests.paymentRequestsLoading
    : workspaceRequests.paymentRequestsLoading;
  const paymentRequests = useMemo(() => {
    if (!chargeScope.scope) return workspaceRequests.paymentRequests;
    if (chargeScope.scope === ALL) return clubRequests.paymentRequests;
    return clubRequests.paymentRequests.filter((item) => item.group === chargeScope.scope);
  }, [chargeScope.scope, workspaceRequests.paymentRequests, clubRequests.paymentRequests]);

  const handleLeaveClubScope = useCallback(() => {
    const next = new URLSearchParams(searchParams);
    next.delete('categoria');
    next.delete('fecha');
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  const filters = useSetState(
    {
      name: initial.name,
      service: initial.service,
      category: initial.category,
      status: initial.status,
      startDate: toDate(initial.startDate),
      endDate: toDate(initial.endDate),
    },
    DEFAULT_FILTERS
  );

  const dateError = fIsAfter(filters.state.startDate, filters.state.endDate);

  const dataFiltered = applyFilter({
    inputData: tableData,
    comparator: getComparator(table.order, table.orderBy),
    filters: filters.state,
    dateError,
    byDueDate: chargeScope.byDueDate,
  });

  // La página de la URL puede quedar fuera de rango (lista que aún carga, menos filas): se muestra la
  // última válida y, ya cargados los datos, se corrige el estado.
  const page = clampPage(table.page, dataFiltered.length, table.rowsPerPage);

  const dataInPage = rowInPage(dataFiltered, page, table.rowsPerPage);

  const canReset =
    !!filters.state.name ||
    filters.state.service.length > 0 ||
    filters.state.category.length > 0 ||
    filters.state.status !== 'all' ||
    (!!filters.state.startDate && !!filters.state.endDate);

  const notFound = (!dataFiltered.length && canReset) || !dataFiltered.length;

  // Totals and tab counts follow the "Tipo de cobro" filter (e.g. only the shop orders).
  const typeData = tableData.filter((invoice) =>
    matchesPaymentType(invoice, filters.state.category)
  );

  const getInvoiceLength = (status) => typeData.filter((item) => item.status === status).length;

  const getTotalAmount = (status) =>
    sumBy(
      typeData.filter((item) => item.status === status),
      (invoice) => invoice.totalAmount
    );

  const getPercentByStatus = (status) => (getInvoiceLength(status) / (typeData.length || 1)) * 100;

  const TABS = [
    {
      value: 'all',
      color: 'default',
      count: typeData.length,
    },
    {
      value: 'approval_pending',
      color: 'secondary',
      count: getInvoiceLength('approval_pending'),
    },
    {
      value: 'pending',
      color: 'warning',
      count: getInvoiceLength('pending'),
    },
    {
      value: 'partial',
      color: 'info',
      count: getInvoiceLength('partial'),
    },
    {
      value: 'overdue',
      color: 'error',
      count: getInvoiceLength('overdue'),
    },
    {
      value: 'paid',
      color: 'success',
      count: getInvoiceLength('paid'),
    },
  ];

  const handleDeleteRow = useCallback(
    (id) => {
      deletePaymentRequest(id, selectedWorkspace?.id);
      const deleteRow = tableData.filter((row) => row.id !== id);

      toast.success(t('delete_success'));

      setTableData(deleteRow);

      table.onUpdatePageDeleteRow(dataInPage.length);
    },
    [dataInPage.length, table, tableData, selectedWorkspace?.id, t]
  );

  const handleDeleteRows = useCallback(() => {
    const deleteRows = tableData.filter((row) => !table.selected.includes(row.id));

    toast.success('Delete success!');

    setTableData(deleteRows);

    table.onUpdatePageDeleteRows({
      totalRowsInPage: dataInPage.length,
      totalRowsFiltered: dataFiltered.length,
    });
  }, [dataFiltered.length, dataInPage.length, table, tableData]);

  const handleEditRow = useCallback(
    (id) => {
      router.push(paths.dashboard.admin.invoice.edit(id));
    },
    [router]
  );

  const handleViewRow = useCallback(
    (id) => {
      router.push(paths.dashboard.admin.invoice.details(id));
    },
    [router]
  );

  const handleFilterStatus = useCallback(
    (event, newValue) => {
      table.onResetPage();
      filters.setState({ status: newValue });
    },
    [filters, table]
  );

  useEffect(() => {
    setTableData(paymentRequests);
  }, [paymentRequests, selectedWorkspace?.id]);

  const { setPage } = table;
  useEffect(() => {
    if (
      !paymentRequestsLoading &&
      tableData.length === paymentRequests.length &&
      page !== table.page
    )
      setPage(page);
  }, [paymentRequestsLoading, tableData.length, paymentRequests.length, page, table.page, setPage]);

  // Estado de la lista <-> URL, en un solo efecto para que nunca se pisen:
  //  1. Si la URL ya no es lo último que esta lista escribió o leyó, alguien navegó (atrás/adelante, menú
  //     "Cobros"): se aplica el estado de la URL. `lastSignature` evita bucles: aplicar o escribir fija la huella,
  //     y los cambios que la propia lista hace a la URL no se vuelven a leer. Son estados locales: no hay
  //     peticiones nuevas (el filtrado es en pantalla).
  //  2. Si no, se escribe el estado en la URL (replace: no llena el historial). Escribir en el buscador espera
  //     un poco para no escribir en cada tecla; el resto se escribe al instante.
  const lastSignature = useRef(listParamsSignature(initial));
  const { setOrder, setOrderBy, setRowsPerPage } = table;
  const { setState: setFilters } = filters;

  const listState = {
    name: filters.state.name,
    status: filters.state.status,
    service: filters.state.service,
    category: filters.state.category,
    startDate: toIsoDate(filters.state.startDate),
    endDate: toIsoDate(filters.state.endDate),
    page: table.page,
    rowsPerPage: table.rowsPerPage,
    orderBy: table.orderBy,
    order: table.order,
    reviewId,
  };
  const currentQuery = searchParams.toString();
  const nextQuery = mergeListParams(searchParams, listState).toString();

  useEffect(() => {
    const external = getExternalListState(searchParams, lastSignature.current);
    if (external) {
      const next = external.state;
      lastSignature.current = external.signature;
      setFilters({
        name: next.name,
        service: next.service,
        category: next.category,
        status: next.status,
        startDate: toDate(next.startDate),
        endDate: toDate(next.endDate),
      });
      setPage(next.page);
      setRowsPerPage(next.rowsPerPage);
      setOrderBy(next.orderBy);
      setOrder(next.order);
      setReviewId(next.reviewId);
      return undefined;
    }

    if (nextQuery === currentQuery) return undefined;

    const timer = setTimeout(
      () => {
        lastSignature.current = listParamsSignature(
          parseListParams(new URLSearchParams(nextQuery))
        );
        setSearchParams(new URLSearchParams(nextQuery), { replace: true });
      },
      getUrlWriteDelay(searchParams, listState)
    );
    return () => clearTimeout(timer);
    // Solo reacciona a la URL y al estado de la lista (nextQuery lo resume): `listState` se recalcula en
    // cada render y las funciones de estado son estables.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, nextQuery]);

  // Revisión rápida: cobros con abono por revisar dentro de la lista actual (filtrada y ordenada).
  const [exporting, setExporting] = useState(false);

  // Exports exactly what the table shows: current tab, filters and order.
  const handleExportExcel = useCallback(async () => {
    setExporting(true);
    try {
      const count = await downloadInvoicesExcel({
        invoices: dataFiltered,
        t,
        fileName: `${t('label_invoice_export_file_name')}-${todayIso()}.xlsx`,
      });
      toast.success(t('label_invoice_export_done', { count }));
    } catch (error) {
      console.error(error);
      toast.error(t('label_export_supplier_failed'));
    } finally {
      setExporting(false);
    }
  }, [dataFiltered, t]);

  const pendingReviewCount = useMemo(() => countPendingReview(dataFiltered), [dataFiltered]);
  const nextReviewId = reviewId ? getNextPendingReviewId(dataFiltered, reviewId) : null;

  return (
    <>
      <DashboardContent>
        <CustomBreadcrumbs
          heading={t('invoices')}
          links={[
            { name: t('app'), href: paths.dashboard.root },
            { name: t('invoice'), href: paths.dashboard.admin.invoice.root },
            { name: t('list') },
          ]}
          sx={{ mb: { xs: 3, md: 5 } }}
          action={
            <Stack
              direction="row"
              spacing={1.5}
              sx={{ flexWrap: 'wrap', justifyContent: 'flex-end' }}
            >
              <Tooltip title={t('label_invoice_export_help')}>
                <span>
                  <LoadingButton
                    variant="soft"
                    loading={exporting}
                    disabled={paymentRequestsLoading || !dataFiltered.length}
                    onClick={handleExportExcel}
                    startIcon={<Iconify icon="vscode-icons:file-type-excel" />}
                  >
                    {t('label_invoice_export')}
                  </LoadingButton>
                </span>
              </Tooltip>

              <Button
                component={RouterLink}
                href={paths.dashboard.admin.invoice.new}
                variant="contained"
                startIcon={<Iconify icon="mingcute:add-line" />}
              >
                {t('new_payment_request')}
              </Button>
            </Stack>
          }
        />

        {chargeScope.scope && (
          <Alert
            severity="info"
            sx={{ mb: 3 }}
            action={
              <Button color="inherit" size="small" onClick={handleLeaveClubScope}>
                {t('label_charges_scope_leave')}
              </Button>
            }
          >
            {chargeScope.scope === ALL
              ? t('label_charges_scope_club')
              : t('label_charges_scope_category', { name: categoryNameOf(chargeScope.scope) })}
            {chargeScope.byDueDate && ` ${t('label_charges_scope_due_date')}`}
          </Alert>
        )}

        <Card sx={{ mb: { xs: 3, md: 5 } }}>
          <Scrollbar sx={{ minHeight: 108 }}>
            <Stack
              direction="row"
              divider={<Divider orientation="vertical" flexItem sx={{ borderStyle: 'dashed' }} />}
              sx={{ py: 2 }}
            >
              <InvoiceAnalytic
                title={t('total')}
                total={typeData.length}
                percent={100}
                price={sumBy(typeData, (invoice) => invoice.totalAmount)}
                icon="solar:bill-list-bold-duotone"
                color={theme.vars.palette.info.main}
              />

              <InvoiceAnalytic
                title={t('approval_pending')}
                total={getInvoiceLength('approval_pending')}
                percent={getPercentByStatus('approval_pending')}
                price={getTotalAmount('approval_pending')}
                icon="solar:file-corrupted-bold-duotone"
                color={theme.palette.secondary.main}
              />

              <InvoiceAnalytic
                title={t('pending')}
                total={getInvoiceLength('pending')}
                percent={getPercentByStatus('pending')}
                price={getTotalAmount('pending')}
                icon="solar:sort-by-time-bold-duotone"
                color={theme.vars.palette.warning.main}
              />

              <InvoiceAnalytic
                title={t('partial')}
                total={getInvoiceLength('partial')}
                percent={getPercentByStatus('partial')}
                price={sumBy(
                  typeData.filter((item) => item.status === 'partial'),
                  getRemainingAmount
                )}
                icon="solar:wallet-money-bold-duotone"
                color={theme.vars.palette.info.main}
              />

              <InvoiceAnalytic
                title={t('overdue')}
                total={getInvoiceLength('overdue')}
                percent={getPercentByStatus('overdue')}
                price={getTotalAmount('overdue')}
                icon="solar:bell-bing-bold-duotone"
                color={theme.vars.palette.error.main}
              />

              <InvoiceAnalytic
                title={t('paid')}
                total={getInvoiceLength('paid')}
                percent={getPercentByStatus('paid')}
                price={getTotalAmount('paid')}
                icon="solar:file-check-bold-duotone"
                color={theme.vars.palette.success.main}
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
              boxShadow: `inset 0 -2px 0 0 ${varAlpha(
                theme.vars.palette.grey['500Channel'],
                0.08
              )}`,
            }}
          >
            {TABS.map((tab) => (
              <Tab
                key={tab.value}
                value={tab.value}
                label={t(tab.value)}
                iconPosition="end"
                icon={
                  <Label
                    variant={
                      ((tab.value === 'all' || tab.value === filters.state.status) && 'filled') ||
                      'soft'
                    }
                    color={tab.color}
                  >
                    {tab.count}
                  </Label>
                }
              />
            ))}
          </Tabs>

          <InvoiceTableToolbar
            filters={filters}
            typeOptions={paymentTypeOptions(tableData)}
            dateError={dateError}
            onResetPage={table.onResetPage}
          />

          {canReset && (
            <InvoiceTableFiltersResult
              filters={filters}
              onResetPage={table.onResetPage}
              totalResults={dataFiltered.length}
              sx={{ p: 2.5, pt: 0 }}
            />
          )}

          <Box sx={{ position: 'relative' }}>
            <TableSelectedAction
              dense={table.dense}
              numSelected={table.selected.length}
              rowCount={dataFiltered.length}
              onSelectAllRows={(checked) => {
                table.onSelectAllRows(
                  checked,
                  dataFiltered.map((row) => row.id)
                );
              }}
              action={
                <Stack direction="row">
                  <Tooltip title={t('label_sent')}>
                    <IconButton color="primary">
                      <Iconify icon="iconamoon:send-fill" />
                    </IconButton>
                  </Tooltip>

                  <Tooltip title={t('label_download')}>
                    <IconButton color="primary">
                      <Iconify icon="eva:download-outline" />
                    </IconButton>
                  </Tooltip>

                  <Tooltip title={t('print')}>
                    <IconButton color="primary">
                      <Iconify icon="solar:printer-minimalistic-bold" />
                    </IconButton>
                  </Tooltip>

                  <Tooltip title={t('delete')}>
                    <IconButton color="primary" onClick={confirm.onTrue}>
                      <Iconify icon="solar:trash-bin-trash-bold" />
                    </IconButton>
                  </Tooltip>
                </Stack>
              }
            />

            <Scrollbar sx={{ minHeight: 444 }}>
              <Table size={table.dense ? 'small' : 'medium'} sx={{ minWidth: 800 }}>
                <TableHeadCustom
                  order={table.order}
                  orderBy={table.orderBy}
                  headLabel={get_table_head(t)}
                  rowCount={dataFiltered.length}
                  numSelected={table.selected.length}
                  onSort={table.onSort}
                  onSelectAllRows={(checked) =>
                    table.onSelectAllRows(
                      checked,
                      dataFiltered.map((row) => row.id)
                    )
                  }
                />

                <TableBody>
                  {dataFiltered
                    .slice(page * table.rowsPerPage, page * table.rowsPerPage + table.rowsPerPage)
                    .map((row) => (
                      <InvoiceTableRow
                        key={row.id}
                        row={row}
                        selected={table.selected.includes(row.id)}
                        onSelectRow={() => table.onSelectRow(row.id)}
                        onViewRow={() => handleViewRow(row.id)}
                        onEditRow={() => handleEditRow(row.id)}
                        onDeleteRow={() => handleDeleteRow(row.id)}
                        onReviewRow={() => setReviewId(row.id)}
                        isActive={row.id === reviewId}
                        isAdminView
                      />
                    ))}

                  <TableEmptyRows
                    height={table.dense ? 56 : 56 + 20}
                    emptyRows={emptyRows(page, table.rowsPerPage, dataFiltered.length)}
                  />

                  <TableNoData notFound={notFound} />
                </TableBody>
              </Table>
            </Scrollbar>
          </Box>

          <TablePaginationCustom
            page={page}
            dense={table.dense}
            count={dataFiltered.length}
            rowsPerPage={table.rowsPerPage}
            onPageChange={table.onChangePage}
            onChangeDense={table.onChangeDense}
            onRowsPerPageChange={table.onChangeRowsPerPage}
          />
        </Card>
      </DashboardContent>

      <InvoiceReviewDrawer
        invoiceId={reviewId}
        pendingCount={pendingReviewCount}
        nextId={nextReviewId}
        onOpenInvoice={setReviewId}
        onClose={() => setReviewId(null)}
      />

      <ConfirmDialog
        open={confirm.value}
        onClose={confirm.onFalse}
        title={t('delete')}
        content={
          <>
            {t('delete_confirmation')} <strong> {table.selected.length} </strong>{' '}
            {t('delete_confirmation_2')}
          </>
        }
        action={
          <Button
            variant="contained"
            color="error"
            onClick={() => {
              handleDeleteRows();
              confirm.onFalse();
            }}
          >
            {t('delete')}
          </Button>
        }
      />
    </>
  );
}

function applyFilter({ inputData, comparator, filters, dateError, byDueDate = false }) {
  const { name, status, service, category, startDate, endDate } = filters;

  const stabilizedThis = inputData.map((el, index) => [el, index]);

  stabilizedThis.sort((a, b) => {
    const order = comparator(a[0], b[0]);
    if (order !== 0) return order;
    return a[1] - b[1];
  });

  inputData = stabilizedThis.map((el) => el[0]);

  if (name) {
    // Concepto, nombre o correo pueden venir vacíos (usuarios sin nombre): no deben tumbar la lista.
    inputData = inputData.filter(
      (invoice) =>
        includesText(invoice.concept, name) ||
        includesText(invoice.paymentRequestTo?.name, name) ||
        includesText(invoice.paymentRequestTo?.email, name)
    );
  }

  if (status !== 'all') {
    inputData = inputData.filter((invoice) => invoice.status === status);
  }

  if (category?.length) {
    inputData = inputData.filter((invoice) => matchesPaymentType(invoice, category));
  }

  if (service.length) {
    inputData = inputData.filter((invoice) =>
      invoice.items.some((filterItem) => service.includes(filterItem.service))
    );
  }

  if (!dateError) {
    if (startDate && endDate) {
      inputData = inputData.filter((invoice) =>
        fIsBetween(chargeRangeDate(invoice, byDueDate), startDate, endDate)
      );
    }
  }

  return inputData;
}
