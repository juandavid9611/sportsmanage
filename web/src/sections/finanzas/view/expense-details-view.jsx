import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Divider from '@mui/material/Divider';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { useBoolean } from 'src/hooks/use-boolean';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import { useGetUsers } from 'src/actions/user';
import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useGetExpense, rejectExpense, approveExpense } from 'src/actions/expenses';

import { Label } from 'src/components/label';
import { Image } from 'src/components/image';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useClubFinance } from '../use-club-finance';
import { getApproveErrorMessage } from '../expense-approve-error';
import { ExpenseMarkPaidDialog } from '../expense-mark-paid-dialog';

// ----------------------------------------------------------------------

const STATUS_COLOR = { pendiente: 'warning', aprobado: 'info', rechazado: 'error', pagado: 'success' };

function Row({ label, value }) {
  return (
    <Stack direction="row" justifyContent="space-between" sx={{ py: 1 }}>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Typography variant="subtitle2">{value || '—'}</Typography>
    </Stack>
  );
}

export function ExpenseDetailsView() {
  const { t } = useTranslation();
  const { id } = useParams();
  // Finanzas del club: el detalle no depende de la categoría seleccionada.
  const { isFinanceAdmin: isAdmin, categoryNameOf } = useClubFinance();
  const { expense, expenseLoading } = useGetExpense(id);
  const { bankAccounts } = useGetBankAccounts();

  // Usuarios de todo el club, incluidos los deshabilitados: quien pidió o aprobó pudo dejar el club después.
  const { users } = useGetUsers(null, true, true);

  const accountName = bankAccounts.find((account) => account.id === expense?.account_id)?.name;
  const userNameOf = (userId) => {
    const found = users.find((item) => item.id === userId);
    return found?.name || found?.email || '';
  };

  const approveConfirm = useBoolean();
  const rejectDialog = useBoolean();
  const markPaidDialog = useBoolean();
  const [rejectReason, setRejectReason] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleApprove = async () => {
    setSubmitting(true);
    try {
      await approveExpense(expense.id);
      toast.success(t('label_expense_approved'));
      approveConfirm.onFalse();
    } catch (error) {
      toast.error(getApproveErrorMessage(error, t));
      approveConfirm.onFalse();
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    setSubmitting(true);
    try {
      await rejectExpense(expense.id, rejectReason);
      toast.success(t('label_expense_rejected'));
      rejectDialog.onFalse();
      setRejectReason('');
    } catch (error) {
      toast.error(error.message);
    } finally {
      setSubmitting(false);
    }
  };

  if (expenseLoading) return <LoadingScreen />;

  if (!expense) {
    return (
      <DashboardContent>
        <EmptyContent
          filled
          title={t('label_expense_not_found')}
          action={
            <Button
              component={RouterLink}
              href={paths.dashboard.finanzas.root}
              startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
              sx={{ mt: 3 }}
            >
              {t('label_back_to_list')}
            </Button>
          }
          sx={{ py: 10 }}
        />
      </DashboardContent>
    );
  }

  const pendingBalance = Math.max((expense?.total_amount || 0) - (expense?.paid_amount || 0), 0);
  // The API rejects editing (409) once any payment exists; the edit screen
  // itself only opens for pendiente, so mirror both rules here.
  const canEdit = expense.status === 'pendiente' && !(expense.paid_amount > 0);

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_expense_details')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: expense?.detail || '' },
        ]}
        action={
          isAdmin &&
          canEdit && (
            <Button
              component={RouterLink}
              href={paths.dashboard.finanzas.edit(expense.id)}
              variant="outlined"
              startIcon={<Iconify icon="solar:pen-bold" />}
            >
              {t('edit')}
            </Button>
          )
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <Card sx={{ p: 3 }}>
        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
          <Typography variant="h6">{expense.detail}</Typography>
          <Label variant="soft" color={STATUS_COLOR[expense.status] || 'default'}>
            {t(`label_status_${expense.status}`)}
          </Label>
        </Stack>

        <Divider sx={{ mb: 2 }} />

        <Row label={t('label_finance_category')} value={categoryNameOf(expense.workspace_id)} />
        <Row label={t('label_expense_team')} value={t(`label_expense_team_${expense.team}`)} />
        <Row
          label={t('label_expense_category')}
          value={[expense.category, expense.subcategory].filter(Boolean).join(' · ')}
        />
        <Row label={t('label_beneficiary')} value={expense.beneficiary_name} />
        <Row label={t('label_expense_date')} value={fDate(expense.expense_date)} />
        <Row label={t('label_total_amount')} value={fCurrency(expense.total_amount)} />
        <Row label={t('label_paid_amount')} value={fCurrency(expense.paid_amount || 0)} />
        <Row label={t('label_pending_balance')} value={fCurrency(pendingBalance)} />
        <Row label={t('label_account')} value={accountName} />
        <Row label={t('label_expense_requested_by')} value={userNameOf(expense.requested_by)} />
        {expense.approved_by && (
          <Row
            label={t('label_expense_approved_by')}
            value={
              <Stack direction="row" spacing={1} alignItems="center" component="span">
                <span>{userNameOf(expense.approved_by) || '—'}</span>
                {expense.self_approved && (
                  <Label variant="soft" color="warning">
                    {t('label_expense_self_approved')}
                  </Label>
                )}
              </Stack>
            }
          />
        )}

        {!!expense.proof_images?.length && (
          <>
            <Typography variant="subtitle2" sx={{ mt: 2, mb: 1 }}>
              {t('label_proof_images')}
            </Typography>
            <Stack direction="row" spacing={1.5} sx={{ flexWrap: 'wrap' }}>
              {expense.proof_images.map((src) => (
                <Link key={src} href={src} target="_blank" rel="noopener">
                  <Box
                    sx={{
                      width: 96,
                      height: 96,
                      borderRadius: 1,
                      overflow: 'hidden',
                    }}
                  >
                    <Image src={src} sx={{ width: 1, height: 1 }} />
                  </Box>
                </Link>
              ))}
            </Stack>
          </>
        )}

        {isAdmin && expense.status !== 'rechazado' && expense.status !== 'pagado' && (
          <>
            <Divider sx={{ my: 3 }} />
            <Stack direction="row" spacing={2} justifyContent="flex-end">
              <Button color="error" variant="outlined" onClick={rejectDialog.onTrue}>
                {t('label_reject')}
              </Button>

              {expense.status === 'pendiente' && (
                <Button variant="contained" onClick={approveConfirm.onTrue}>
                  {t('label_approve')}
                </Button>
              )}

              {expense.status === 'aprobado' && (
                <Button variant="contained" onClick={markPaidDialog.onTrue}>
                  {t('label_mark_paid')}
                </Button>
              )}
            </Stack>
          </>
        )}
      </Card>

      <ConfirmDialog
        open={approveConfirm.value}
        onClose={approveConfirm.onFalse}
        title={t('label_approve')}
        content={t('label_confirm_approve_expense')}
        action={
          <LoadingButton variant="contained" loading={submitting} onClick={handleApprove}>
            {t('label_approve')}
          </LoadingButton>
        }
      />

      <Dialog open={rejectDialog.value} onClose={rejectDialog.onFalse} maxWidth="xs" fullWidth>
        <DialogTitle>{t('label_reject')}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ color: 'text.secondary', mb: 2 }}>
            {t('label_confirm_reject_expense')}
          </Typography>
          <TextField
            fullWidth
            multiline
            rows={3}
            value={rejectReason}
            onChange={(event) => setRejectReason(event.target.value)}
            label={t('label_rejection_reason')}
          />
        </DialogContent>
        <DialogActions>
          <Button variant="soft" color="inherit" onClick={rejectDialog.onFalse}>
            {t('label_close')}
          </Button>
          <LoadingButton variant="contained" color="error" loading={submitting} onClick={handleReject}>
            {t('label_reject')}
          </LoadingButton>
        </DialogActions>
      </Dialog>

      {markPaidDialog.value && (
        <ExpenseMarkPaidDialog
          open={markPaidDialog.value}
          onClose={markPaidDialog.onFalse}
          expense={expense}
        />
      )}
    </DashboardContent>
  );
}
