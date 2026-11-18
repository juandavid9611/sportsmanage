import { useTranslation } from 'react-i18next';
import { useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Card from '@mui/material/Card';
import Table from '@mui/material/Table';
import Stack from '@mui/material/Stack';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TableBody from '@mui/material/TableBody';
import { useTheme } from '@mui/material/styles';
import IconButton from '@mui/material/IconButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { useBoolean } from 'src/hooks/use-boolean';
import { useSetState } from 'src/hooks/use-set-state';

import { sumBy } from 'src/utils/helper';
import { fIsAfter, fIsBetween } from 'src/utils/format-time';
import { getRemainingAmount } from 'src/utils/payment-request';

import { varAlpha } from 'src/theme/styles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { markTourSeen, useGetTourPreferences } from 'src/actions/user';
import { useGetPaymentRequestsByUser } from 'src/actions/paymentRequest';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { Walktour, useWalktour } from 'src/components/walktour';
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

import { useAuthContext } from 'src/auth/hooks';

import { InvoiceAnalytic } from '../invoice-analytic';
import { InvoiceTableRow } from '../invoice-table-row';
import { InvoiceTableToolbar } from '../invoice-table-toolbar';
import { InvoiceTableFiltersResult } from '../invoice-table-filters-result';

// ----------------------------------------------------------------------

function get_table_head(t) {
  return [
    { id: '', width: 88 },
    { id: 'price', label: t('amount') },
    { id: 'status', label: t('status') },
    { id: 'concept', label: t('concept') },
    { id: 'createDate', label: t('creation') },
    { id: 'dueDate', label: t('due') },
    { id: '' },
  ];
}

// ----------------------------------------------------------------------

export function UserInvoiceListView() {
  const { t } = useTranslation();

  const theme = useTheme();

  const router = useRouter();

  const table = useTable({ defaultOrderBy: 'createDate' });

  const confirm = useBoolean();

  const [tableData, setTableData] = useState([]);

  const { user } = useAuthContext();
  const { selectedWorkspace } = useWorkspace();

  const { paymentRequests, paymentRequestsLoading, paymentRequestsEmpty } =
    useGetPaymentRequestsByUser(user.id, selectedWorkspace?.id);

  const filters = useSetState({
    name: '',
    service: [],
    status: 'all',
    startDate: null,
    endDate: null,
  });

  // Walktour state — fast-path local cache, API fallback for new browsers
  const [hasSeenInvoiceTour, setHasSeenInvoiceTour] = useState(
    () => !!localStorage.getItem('invoice-payment-tour-seen')
  );

  const { tourPreferences, tourPrefsLoading } = useGetTourPreferences(
    !hasSeenInvoiceTour ? user.id : null
  );

  const [tourHelpers, setTourHelpers] = useState(null);

  const walktour = useWalktour({
    defaultRun: false,
    steps: [
      {
        target: '#invoice-analytics-summary',
        title: `💰 ${t('tour_invoice_step1_title')}`,
        placement: 'bottom',
        disableBeacon: true,
        hideCloseButton: true,
        content: (
          <Box sx={{ typography: 'body2', color: 'text.secondary' }}>
            {t('tour_invoice_step1_body')}
          </Box>
        ),
      },
      {
        target: '#invoice-analytics-summary',
        title: `📊 ${t('tour_invoice_step2_title')}`,
        placement: 'bottom',
        disableBeacon: true,
        content: (
          <Stack spacing={1} sx={{ typography: 'body2', color: 'text.secondary' }}>
            <Box>{t('tour_invoice_step2_body')}</Box>
            <Box component="ul" sx={{ pl: 2, m: 0 }}>
              <li>
                <strong style={{ color: theme.vars.palette.error.main }}>{t('overdue')}:</strong>{' '}
                {t('tour_invoice_step2_overdue')}
              </li>
              <li>
                <strong style={{ color: theme.vars.palette.warning.main }}>{t('pending')}:</strong>{' '}
                {t('tour_invoice_step2_pending')}
              </li>
              <li>
                <strong style={{ color: theme.palette.secondary.main }}>
                  {t('approval_pending')}:
                </strong>{' '}
                {t('tour_invoice_step2_approval_pending')}
              </li>
              <li>
                <strong style={{ color: theme.vars.palette.success.main }}>{t('paid')}:</strong>{' '}
                {t('tour_invoice_step2_paid')}
              </li>
            </Box>
          </Stack>
        ),
      },
      {
        target: '#invoice-table-container',
        title: `📤 ${t('tour_invoice_step3_title')}`,
        placement: 'top',
        disableBeacon: true,
        content: (
          <Stack spacing={1.5} sx={{ typography: 'body2', color: 'text.secondary' }}>
            <Box>
              {t('tour_invoice_step3_body_prefix')}
              <strong> {t('label_upload_lowercase')} </strong>
              <Iconify
                icon="lets-icons:upload-fill"
                sx={{ ml: 0.5, verticalAlign: 'middle', color: 'primary.main' }}
              />
              {t('tour_invoice_step3_body_suffix')}
            </Box>
            <Box
              sx={{
                fontSize: '0.875rem',
                opacity: 0.8,
                bgcolor: 'action.hover',
                p: 1.5,
                borderRadius: 1,
              }}
            >
              💡 <strong>{t('word_tip')}:</strong> {t('tour_invoice_step3_tip')}
            </Box>
          </Stack>
        ),
      },
      {
        target: '#invoice-status-tabs',
        title: `🔍 ${t('tour_invoice_step4_title')}`,
        placement: 'bottom',
        disableBeacon: true,
        content: (
          <Box sx={{ typography: 'body2', color: 'text.secondary' }}>
            {t('tour_invoice_step4_body')}
          </Box>
        ),
      },
    ],
  });

  useEffect(() => {
    if (hasSeenInvoiceTour) return;
    if (tourPrefsLoading) return;

    if (tourPreferences['invoice-payment']) {
      localStorage.setItem('invoice-payment-tour-seen', 'true');
      setHasSeenInvoiceTour(true);
    } else {
      walktour.setRun(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tourPrefsLoading]);

  const handleTourCallback = (data) => {
    const { action } = data;

    if (action === 'reset') {
      localStorage.setItem('invoice-payment-tour-seen', 'true');
      setHasSeenInvoiceTour(true);
      markTourSeen(user.id, 'invoice-payment');
    }

    walktour.onCallback(data);
  };

  const handleSetHelpers = (helpers) => {
    setTourHelpers(helpers);
    walktour.setHelpers(helpers);
  };

  const dateError = fIsAfter(filters.state.startDate, filters.state.endDate);

  const dataFiltered = applyFilter({
    inputData: tableData,
    comparator: getComparator(table.order, table.orderBy),
    filters: filters.state,
    dateError,
  });

  const dataInPage = rowInPage(dataFiltered, table.page, table.rowsPerPage);

  const canReset =
    !!filters.state.name ||
    filters.state.service.length > 0 ||
    filters.state.status !== 'all' ||
    (!!filters.state.startDate && !!filters.state.endDate);

  const notFound = (!dataFiltered.length && canReset) || !dataFiltered.length;

  const getInvoiceLength = (status) => tableData.filter((item) => item.status === status).length;

  const getTotalAmount = (status) =>
    sumBy(
      tableData.filter((item) => item.status === status),
      (invoice) => invoice.totalAmount
    );

  const getPercentByStatus = (status) => (getInvoiceLength(status) / tableData.length) * 100;

  const TABS = [
    {
      value: 'all',
      color: 'default',
      count: tableData.length,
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

  const handleEditRow = useCallback(
    (id) => {
      router.push(paths.dashboard.admin.invoice.edit(id));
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
  }, [paymentRequests]);

  return (
    <>
      <Walktour
        run={walktour.run}
        steps={walktour.steps}
        callback={handleTourCallback}
        getHelpers={handleSetHelpers}
        scrollToFirstStep
        disableBeacon
        disableOverlayClose
      />
      <DashboardContent>
        <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: { xs: 3, md: 5 } }}>
          <CustomBreadcrumbs
            heading={t('user_invoices')}
            links={[{ name: t('app'), href: paths.dashboard.root }, { name: t('list') }]}
            sx={{ mb: 0, flexGrow: 1 }}
          />
          <Tooltip title={t('tour_invoice_view_tutorial')}>
            <IconButton
              onClick={() => {
                setHasSeenInvoiceTour(false);
                walktour.setRun(true);
              }}
              color="primary"
              sx={{
                bgcolor: 'action.hover',
                '&:hover': { bgcolor: 'action.selected' },
              }}
            >
              <Iconify icon="eva:question-mark-circle-fill" width={24} />
            </IconButton>
          </Tooltip>
        </Stack>

        <Card id="invoice-analytics-summary" sx={{ mb: { xs: 3, md: 5 } }}>
          <Scrollbar sx={{ minHeight: 108 }}>
            <Stack
              direction="row"
              divider={<Divider orientation="vertical" flexItem sx={{ borderStyle: 'dashed' }} />}
              sx={{ py: 2 }}
            >
              <InvoiceAnalytic
                title={t('overdue')}
                total={getInvoiceLength('overdue')}
                percent={getPercentByStatus('overdue')}
                price={getTotalAmount('overdue')}
                icon="solar:bell-bing-bold-duotone"
                color={theme.vars.palette.error.main}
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
                  tableData.filter((item) => item.status === 'partial'),
                  getRemainingAmount
                )}
                icon="solar:wallet-money-bold-duotone"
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
                title={t('paid')}
                total={getInvoiceLength('paid')}
                percent={getPercentByStatus('paid')}
                price={getTotalAmount('paid')}
                icon="solar:file-check-bold-duotone"
                color={theme.vars.palette.success.main}
              />
              <InvoiceAnalytic
                title={t('total')}
                total={tableData.length}
                percent={100}
                price={sumBy(tableData, (invoice) => invoice.totalAmount)}
                icon="solar:bill-list-bold-duotone"
                color={theme.vars.palette.info.main}
              />
            </Stack>
          </Scrollbar>
        </Card>

        <Card>
          <Tabs
            id="invoice-status-tabs"
            value={filters.state.status}
            onChange={handleFilterStatus}
            sx={{
              px: 2.5,
              boxShadow: `inset 0 -2px 0 0 ${varAlpha(theme.vars.palette.grey['500Channel'], 0.08)}`,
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

          <Box id="invoice-table-container" sx={{ position: 'relative' }}>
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
                  headLabel={get_table_head(t, false)}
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
                    .slice(
                      table.page * table.rowsPerPage,
                      table.page * table.rowsPerPage + table.rowsPerPage
                    )
                    .map((row) => (
                      <InvoiceTableRow
                        key={row.id}
                        row={row}
                        selected={table.selected.includes(row.id)}
                        onSelectRow={() => table.onSelectRow(row.id)}
                        onEditRow={() => handleEditRow(row.id)}
                        isAdmin={false}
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
    </>
  );
}

function applyFilter({ inputData, comparator, filters, dateError }) {
  const { name, status, service, startDate, endDate } = filters;

  const stabilizedThis = inputData.map((el, index) => [el, index]);

  stabilizedThis.sort((a, b) => {
    const order = comparator(a[0], b[0]);
    if (order !== 0) return order;
    return a[1] - b[1];
  });

  inputData = stabilizedThis.map((el) => el[0]);

  if (name) {
    // Concepto, nombre o correo pueden venir vacíos (usuarios sin nombre): no deben tumbar la lista.
    const query = name.toLowerCase();
    const matches = (value) => (value || '').toLowerCase().includes(query);
    inputData = inputData.filter(
      (invoice) =>
        matches(invoice.concept) ||
        matches(invoice.paymentRequestTo?.name) ||
        matches(invoice.paymentRequestTo?.email)
    );
  }

  if (status !== 'all') {
    inputData = inputData.filter((invoice) => invoice.status === status);
  }

  if (service.length) {
    inputData = inputData.filter((invoice) =>
      invoice.items.some((filterItem) => service.includes(filterItem.service))
    );
  }

  if (!dateError) {
    if (startDate && endDate) {
      inputData = inputData.filter((invoice) => fIsBetween(invoice.createDate, startDate, endDate));
    }
  }

  return inputData;
}
