import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { useState, useEffect, useCallback } from 'react';

import Card from '@mui/material/Card';
import Table from '@mui/material/Table';
import Button from '@mui/material/Button';
import TableBody from '@mui/material/TableBody';
import LoadingButton from '@mui/lab/LoadingButton';
import TableContainer from '@mui/material/TableContainer';

import { paths } from 'src/routes/paths';

import { DashboardContent } from 'src/layouts/dashboard';
import { deleteBankAccount, updateBankAccount, useGetBankAccounts } from 'src/actions/bankAccounts';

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

import { BankAccountTableRow } from '../bank-account-table-row';
import { BankAccountNewEditDialog } from '../bank-account-new-edit-dialog';
import { BankAccountAdjustmentsDialog } from '../bank-account-adjustments-dialog';

// ----------------------------------------------------------------------

const TABLE_HEAD = [
  { id: 'name', label: 'label_account_name' },
  { id: 'type', label: 'label_account_type' },
  { id: 'balance', label: 'label_balance', align: 'right' },
  { id: '', width: 88 },
];

export function BankAccountListView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  const table = useTable({ defaultRowsPerPage: 25 });
  // Cuentas de todo el club: no cambian al cambiar de categoría.
  const { bankAccounts, bankAccountsLoading, bankAccountsError } = useGetBankAccounts();

  const [dialogOpen, setDialogOpen] = useState(false);
  const [currentAccount, setCurrentAccount] = useState(null);
  // Confirmar desactivar o reactivar. `confirm.account` se conserva al cerrar para que el nombre no quede en blanco
  // mientras el diálogo se desvanece; `busy` evita un segundo PUT por doble clic y no deja cerrar a mitad de la llamada.
  const [confirm, setConfirm] = useState({ action: null, account: null, open: false });
  const [busy, setBusy] = useState(false);
  const [adjustTarget, setAdjustTarget] = useState(null);

  // ?cuenta=<id> (p. ej. desde el Resumen financiero) abre los movimientos de esa cuenta una vez cargadas.
  const [searchParams, setSearchParams] = useSearchParams();
  const linkedAccountId = searchParams.get('cuenta');
  useEffect(() => {
    if (!linkedAccountId || bankAccountsLoading) return;
    const account = bankAccounts.find((item) => item.id === linkedAccountId);
    if (account) setAdjustTarget(account);
  }, [linkedAccountId, bankAccounts, bankAccountsLoading]);

  const handleCloseAdjustments = useCallback(() => {
    setAdjustTarget(null);
    if (searchParams.has('cuenta')) {
      const next = new URLSearchParams(searchParams);
      next.delete('cuenta');
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const handleOpenCreate = useCallback(() => {
    setCurrentAccount(null);
    setDialogOpen(true);
  }, []);

  const handleOpenEdit = useCallback((account) => {
    setCurrentAccount(account);
    setDialogOpen(true);
  }, []);

  const openConfirm = useCallback((action, account) => {
    setConfirm({ action, account, open: true });
  }, []);

  const closeConfirm = useCallback(() => {
    if (busy) return;
    setConfirm((prev) => ({ ...prev, open: false }));
  }, [busy]);

  // Desactivar es borrado lógico. Reactivar (PUT con solo is_active=true) la deja como estaba y vuelve a aparecer
  // para registrar pagos, ingresos y egresos.
  const handleConfirm = useCallback(async () => {
    if (busy || !confirm.account) return;
    const reactivate = confirm.action === 'reactivate';
    setBusy(true);
    try {
      if (reactivate) {
        await updateBankAccount(confirm.account.id, { is_active: true });
      } else {
        await deleteBankAccount(confirm.account.id);
      }
      toast.success(t(reactivate ? 'label_account_reactivated' : 'label_account_deactivated'));
    } catch (error) {
      toast.error(error.message);
    } finally {
      setBusy(false);
      setConfirm((prev) => ({ ...prev, open: false }));
    }
  }, [busy, confirm, t]);

  const reactivating = confirm.action === 'reactivate';

  if (bankAccountsLoading) return <LoadingScreen />;

  if (bankAccountsError) {
    return (
      <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
        <EmptyContent filled title={t('label_finanzas_load_error')} sx={{ py: 10 }} />
      </DashboardContent>
    );
  }

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_bank_accounts')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_bank_accounts') },
        ]}
        action={
          <Button
            variant="contained"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={handleOpenCreate}
          >
            {t('label_add_account')}
          </Button>
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <Card>
        <TableContainer sx={{ position: 'relative', overflow: 'unset' }}>
          <Table size="medium">
            <TableHeadCustom
              headLabel={TABLE_HEAD.map((cell) => ({ ...cell, label: cell.label ? t(cell.label) : '' }))}
              rowCount={bankAccounts.length}
            />

            <TableBody>
              {bankAccounts
                .slice(
                  table.page * table.rowsPerPage,
                  table.page * table.rowsPerPage + table.rowsPerPage
                )
                .map((account) => (
                  <BankAccountTableRow
                    key={account.id}
                    account={account}
                    onEdit={() => handleOpenEdit(account)}
                    onDeactivate={() => openConfirm('deactivate', account)}
                    onReactivate={() => openConfirm('reactivate', account)}
                    onAdjust={() => setAdjustTarget(account)}
                  />
                ))}

              <TableNoData notFound={!bankAccounts.length} sx={{ py: 6 }} />
            </TableBody>
          </Table>
        </TableContainer>

        <TablePaginationCustom
          page={table.page}
          dense={table.dense}
          count={bankAccounts.length}
          rowsPerPage={table.rowsPerPage}
          onPageChange={table.onChangePage}
          onRowsPerPageChange={table.onChangeRowsPerPage}
        />
      </Card>

      {dialogOpen && (
        <BankAccountNewEditDialog
          open={dialogOpen}
          currentAccount={currentAccount}
          onClose={() => setDialogOpen(false)}
        />
      )}

      {adjustTarget && (
        <BankAccountAdjustmentsDialog
          open={!!adjustTarget}
          account={adjustTarget}
          onClose={handleCloseAdjustments}
        />
      )}

      <ConfirmDialog
        open={confirm.open}
        onClose={closeConfirm}
        title={t(reactivating ? 'label_reactivate_account' : 'label_deactivate_account')}
        content={
          reactivating
            ? t('label_reactivate_account_confirm', { name: confirm.account?.name || '' })
            : confirm.account?.name
        }
        action={
          <LoadingButton
            variant="contained"
            color={reactivating ? 'success' : 'error'}
            loading={busy}
            onClick={handleConfirm}
          >
            {t(reactivating ? 'label_reactivate_account' : 'label_deactivate_account')}
          </LoadingButton>
        }
      />
    </DashboardContent>
  );
}
