import { useTranslation } from 'react-i18next';
import { useMemo, useState, useEffect, useCallback } from 'react';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Tabs from '@mui/material/Tabs';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import MenuList from '@mui/material/MenuList';
import TableBody from '@mui/material/TableBody';
import IconButton from '@mui/material/IconButton';
import LoadingButton from '@mui/lab/LoadingButton';
import ListItemText from '@mui/material/ListItemText';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { useBoolean } from 'src/hooks/use-boolean';
import { useSetState } from 'src/hooks/use-set-state';

import { fIsAfter, fIsBetween } from 'src/utils/format-time';

import { varAlpha } from 'src/theme/styles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  deleteOrder,
  useGetOrders,
  setOrderDeliveryCheck,
  setOrderProviderCheck,
} from 'src/actions/order';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';
import { usePopover, CustomPopover } from 'src/components/custom-popover';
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

import { OrderTableRow } from '../order-table-row';
import { ORDER_STATUS_OPTIONS } from '../order-status';
import { OrderTableToolbar } from '../order-table-toolbar';
import { OrderTableFiltersResult } from '../order-table-filters-result';
import { isOrderExportable, downloadSupplierExcel } from '../order-supplier-export';

// ----------------------------------------------------------------------

const STATUS_OPTIONS = [{ value: 'all', label: 'all' }, ...ORDER_STATUS_OPTIONS];

// label values below are i18n keys, resolved via t() at render time.
const TABLE_HEAD = [
  { id: '', width: 88 },
  { id: 'orderNumber', label: 'order', width: 88 },
  { id: 'name', label: 'label_customer' },
  { id: 'createdAt', label: 'label_date', width: 140 },
  {
    id: 'totalQuantity',
    label: 'label_items',
    width: 120,
    align: 'center',
  },
  { id: 'totalAmount', label: 'price', width: 140 },
  { id: 'status', label: 'status', width: 110 },
  { id: 'providerCheck', label: 'label_provider', width: 100, align: 'center' },
  { id: 'deliveryCheck', label: 'label_delivered', width: 100, align: 'center' },
  { id: '', width: 88 },
];

const OPS_OPTIONS = [
  { value: 'all', label: 'all' },
  { value: 'pendingProvider', label: 'label_ops_pending_provider' },
  { value: 'pendingDelivery', label: 'label_ops_pending_delivery' },
  { value: 'bothDone', label: 'label_ops_both_done' },
];

// ----------------------------------------------------------------------

export function OrderListView() {
  const { t } = useTranslation();
  const table = useTable({ defaultOrderBy: 'orderNumber' });

  const router = useRouter();

  const confirm = useBoolean();

  const { orders, ordersLoading } = useGetOrders();

  const { workspaces, allWorkspaces } = useWorkspace();

  const workspaceNames = useMemo(() => {
    const names = {};
    [...(allWorkspaces || []), ...(workspaces || [])].forEach((w) => {
      if (w?.id) names[w.id] = w.name;
    });
    return names;
  }, [allWorkspaces, workspaces]);

  const [exporting, setExporting] = useState(false);

  const [tableData, setTableData] = useState([]);

  useEffect(() => {
    if (orders.length) {
      setTableData(orders);
    }
  }, [orders]);

  const filters = useSetState({
    name: '',
    status: 'all',
    ops: 'all',
    startDate: null,
    endDate: null,
  });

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
    filters.state.status !== 'all' ||
    filters.state.ops !== 'all' ||
    (!!filters.state.startDate && !!filters.state.endDate);

  const notFound = (!dataFiltered.length && canReset) || !dataFiltered.length;

  const handleDeleteRow = useCallback(
    async (id) => {
      try {
        await deleteOrder(id);
        const deleteRow = tableData.filter((row) => row.id !== id);
        toast.success(t('delete_success'));
        setTableData(deleteRow);
        table.onUpdatePageDeleteRow(dataInPage.length);
      } catch (error) {
        toast.error(error.message || t('label_delete_failed'));
      }
    },
    [dataInPage.length, table, tableData, t]
  );

  const handleDeleteRows = useCallback(async () => {
    try {
      await Promise.all(table.selected.map((id) => deleteOrder(id)));
      const deleteRows = tableData.filter((row) => !table.selected.includes(row.id));
      toast.success(t('delete_success'));
      setTableData(deleteRows);
      table.onUpdatePageDeleteRows({
        totalRowsInPage: dataInPage.length,
        totalRowsFiltered: dataFiltered.length,
      });
    } catch (error) {
      toast.error(error.message || t('label_delete_failed'));
    }
  }, [dataFiltered.length, dataInPage.length, table, tableData, t]);

  const exportMenu = usePopover();

  // Exports every created order (ignores the table tabs/filters); `scope` picks paid/unpaid.
  const handleExportSupplier = useCallback(
    async (scope) => {
      exportMenu.onClose();
      setExporting(true);
      try {
        const count = await downloadSupplierExcel({
          orders: tableData,
          workspaceNames,
          t,
          scope,
          fileName: `${t('label_export_file_name')}-${t(`label_export_scope_file_${scope}`)}-${new Date().toISOString().slice(0, 10)}.xlsx`,
        });
        if (count) {
          toast.success(t('label_export_supplier_done', { count }));
        } else {
          toast.warning(t('label_export_supplier_empty'));
        }
      } catch (error) {
        console.error(error);
        toast.error(t('label_export_supplier_failed'));
      } finally {
        setExporting(false);
      }
    },
    [exportMenu, tableData, workspaceNames, t]
  );

  const [bulkBusy, setBulkBusy] = useState(null); // 'provider' | 'delivery' | null

  const selectedOrders = useMemo(
    () => tableData.filter((row) => table.selected.includes(row.id)),
    [tableData, table.selected]
  );

  // Selected orders -> Excel for the supplier, then mark them as sent (provider check).
  // Orders already marked keep their original date; cancelled/refunded are skipped.
  const handleSendSelectedToSupplier = useCallback(async () => {
    const toExport = selectedOrders.filter(isOrderExportable);
    if (!toExport.length) {
      toast.warning(t('label_export_supplier_empty'));
      return;
    }
    setBulkBusy('provider');
    try {
      const today = new Date().toISOString().slice(0, 10);
      const count = await downloadSupplierExcel({
        orders: toExport,
        workspaceNames,
        t,
        scope: 'all',
        fileName: `${t('label_export_file_name')}-${t('label_export_scope_file_selected')}-${today}.xlsx`,
      });
      const pending = toExport.filter((o) => !o.providerCheck?.checked);
      const failed = await runInBatches(pending, (o) =>
        setOrderProviderCheck(o.id, true, t('label_provider_check_note', { date: today }))
      );
      if (failed) {
        toast.warning(t('label_bulk_check_partial', { failed, total: pending.length }));
      } else {
        toast.success(t('label_sent_to_supplier_done', { count, orders: toExport.length }));
        table.onSelectAllRows(false, []);
      }
    } catch (error) {
      console.error(error);
      toast.error(t('label_export_supplier_failed'));
    } finally {
      setBulkBusy(null);
    }
  }, [selectedOrders, workspaceNames, t, table]);

  const handleMarkSelectedDelivered = useCallback(async () => {
    const pending = selectedOrders.filter((o) => isOrderExportable(o) && !o.deliveryCheck?.checked);
    if (!pending.length) {
      toast.info(t('label_already_delivered'));
      return;
    }
    setBulkBusy('delivery');
    try {
      const failed = await runInBatches(pending, (o) => setOrderDeliveryCheck(o.id, true));
      if (failed) {
        toast.warning(t('label_bulk_check_partial', { failed, total: pending.length }));
      } else {
        toast.success(t('label_marked_delivered_done', { count: pending.length }));
        table.onSelectAllRows(false, []);
      }
    } finally {
      setBulkBusy(null);
    }
  }, [selectedOrders, t, table]);

  const handleViewRow = useCallback(
    (id) => {
      router.push(paths.dashboard.order.details(id));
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

  return (
    <>
      <DashboardContent>
        <CustomBreadcrumbs
          heading={t('list')}
          links={[
            { name: t('label_dashboard'), href: paths.dashboard.root },
            { name: t('order'), href: paths.dashboard.order.root },
            { name: t('list') },
          ]}
          action={
            <LoadingButton
              variant="contained"
              loading={exporting}
              disabled={ordersLoading || !tableData.length}
              onClick={exportMenu.onOpen}
              startIcon={<Iconify icon="vscode-icons:file-type-excel" />}
              endIcon={<Iconify icon="eva:arrow-ios-downward-fill" />}
            >
              {t('label_export_supplier')}
            </LoadingButton>
          }
          sx={{ mb: { xs: 3, md: 5 } }}
        />

        <Card>
          <Tabs
            value={filters.state.status}
            onChange={handleFilterStatus}
            sx={{
              px: 2.5,
              boxShadow: (theme) =>
                `inset 0 -2px 0 0 ${varAlpha(theme.vars.palette.grey['500Channel'], 0.08)}`,
            }}
          >
            {STATUS_OPTIONS.map((tab) => (
              <Tab
                key={tab.value}
                iconPosition="end"
                value={tab.value}
                label={t(tab.label)}
                icon={
                  <Label
                    variant={
                      ((tab.value === 'all' || tab.value === filters.state.status) && 'filled') ||
                      'soft'
                    }
                    color={
                      (tab.value === 'completed' && 'success') ||
                      (tab.value === 'pending' && 'warning') ||
                      (tab.value === 'cancelled' && 'error') ||
                      'default'
                    }
                  >
                    {['completed', 'pending', 'cancelled', 'refunded'].includes(tab.value)
                      ? tableData.filter((user) => user.status === tab.value).length
                      : tableData.length}
                  </Label>
                }
              />
            ))}
          </Tabs>

          <OrderTableToolbar
            filters={filters}
            onResetPage={table.onResetPage}
            dateError={dateError}
            opsOptions={OPS_OPTIONS}
          />

          {canReset && (
            <OrderTableFiltersResult
              filters={filters}
              totalResults={dataFiltered.length}
              onResetPage={table.onResetPage}
              sx={{ p: 2.5, pt: 0 }}
            />
          )}

          <Box sx={{ position: 'relative' }}>
            <TableSelectedAction
              dense={table.dense}
              numSelected={table.selected.length}
              rowCount={dataFiltered.length}
              onSelectAllRows={(checked) =>
                table.onSelectAllRows(
                  checked,
                  dataFiltered.map((row) => row.id)
                )
              }
              action={
                <Stack direction="row" spacing={1} alignItems="center">
                  <Tooltip title={t('label_send_to_supplier_help')}>
                    <span>
                      <LoadingButton
                        size="small"
                        variant="contained"
                        loading={bulkBusy === 'provider'}
                        disabled={!!bulkBusy}
                        onClick={handleSendSelectedToSupplier}
                        startIcon={<Iconify icon="solar:delivery-bold" />}
                      >
                        {t('label_send_to_supplier')}
                      </LoadingButton>
                    </span>
                  </Tooltip>

                  <Tooltip title={t('label_mark_delivered_help')}>
                    <span>
                      <LoadingButton
                        size="small"
                        variant="contained"
                        color="success"
                        loading={bulkBusy === 'delivery'}
                        disabled={!!bulkBusy}
                        onClick={handleMarkSelectedDelivered}
                        startIcon={<Iconify icon="eva:checkmark-circle-2-fill" />}
                      >
                        {t('label_delivered')}
                      </LoadingButton>
                    </span>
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
              <Table size={table.dense ? 'small' : 'medium'} sx={{ minWidth: 960 }}>
                <TableHeadCustom
                  order={table.order}
                  orderBy={table.orderBy}
                  headLabel={TABLE_HEAD}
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
                      <OrderTableRow
                        key={row.id}
                        row={row}
                        selected={table.selected.includes(row.id)}
                        onSelectRow={() => table.onSelectRow(row.id)}
                        onDeleteRow={() => handleDeleteRow(row.id)}
                        onViewRow={() => handleViewRow(row.id)}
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

      <CustomPopover
        open={exportMenu.open}
        anchorEl={exportMenu.anchorEl}
        onClose={exportMenu.onClose}
        slotProps={{ arrow: { placement: 'top-right' } }}
      >
        <MenuList sx={{ maxWidth: 320 }}>
          {['all', 'unpaid', 'paid'].map((scope) => (
            <MenuItem key={scope} onClick={() => handleExportSupplier(scope)}>
              <ListItemText
                primary={t(`label_export_scope_${scope}`)}
                secondary={t(`label_export_scope_${scope}_help`)}
                secondaryTypographyProps={{ sx: { whiteSpace: 'normal' } }}
              />
            </MenuItem>
          ))}
        </MenuList>
      </CustomPopover>

      <ConfirmDialog
        open={confirm.value}
        onClose={confirm.onFalse}
        title={t('delete')}
        content={
          <>
            {t('label_confirm_delete_prefix')} <strong> {table.selected.length} </strong>{' '}
            {t('label_confirm_delete_suffix_items')}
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

function applyFilter({ inputData, comparator, filters, dateError }) {
  const { status, ops, name, startDate, endDate } = filters;

  const stabilizedThis = inputData.map((el, index) => [el, index]);

  stabilizedThis.sort((a, b) => {
    const order = comparator(a[0], b[0]);
    if (order !== 0) return order;
    return a[1] - b[1];
  });

  inputData = stabilizedThis.map((el) => el[0]);

  if (name) {
    inputData = inputData.filter(
      (order) =>
        order.orderNumber.toLowerCase().indexOf(name.toLowerCase()) !== -1 ||
        order.customer.name.toLowerCase().indexOf(name.toLowerCase()) !== -1 ||
        order.customer.email.toLowerCase().indexOf(name.toLowerCase()) !== -1
    );
  }

  if (status !== 'all') {
    inputData = inputData.filter((order) => order.status === status);
  }

  if (ops && ops !== 'all') {
    inputData = inputData.filter((order) => {
      const provider = !!order.providerCheck?.checked;
      const delivery = !!order.deliveryCheck?.checked;
      if (ops === 'pendingProvider') return !provider;
      if (ops === 'pendingDelivery') return !delivery;
      if (ops === 'bothDone') return provider && delivery;
      return true;
    });
  }

  if (!dateError) {
    if (startDate && endDate) {
      inputData = inputData.filter((order) => fIsBetween(order.createdAt, startDate, endDate));
    }
  }

  return inputData;
}

// Runs `fn` over the orders a few at a time; returns how many failed.
async function runInBatches(orders, fn, size = 5) {
  let failed = 0;
  for (let i = 0; i < orders.length; i += size) {
    // eslint-disable-next-line no-await-in-loop
    const results = await Promise.allSettled(orders.slice(i, i + size).map(fn));
    failed += results.filter((r) => r.status === 'rejected').length;
  }
  return failed;
}
