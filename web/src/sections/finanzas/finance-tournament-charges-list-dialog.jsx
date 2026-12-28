import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

import Table from '@mui/material/Table';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Tooltip from '@mui/material/Tooltip';
import TableRow from '@mui/material/TableRow';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import TableContainer from '@mui/material/TableContainer';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import { useGetUsers } from 'src/actions/user';
import { useGetFinanceTournamentCharges } from 'src/actions/finance-tournaments';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { useClubFinance } from './use-club-finance';
import { chargePaid, chargePayeeName, chargeStatusOption } from './finance-tournament-logic';

// ----------------------------------------------------------------------
// "Ver cobros": los cobros vinculados al torneo (GET /payment_requests/club?tournament_id=), de
// cualquier categoría, con lo pagado y el estado. Cada uno abre su edición en Cobros. Con `looseCharges` lista esos
// cobros (los que no tienen torneo) en vez de pedir los de uno.

export function FinanceTournamentChargesListDialog({
  open,
  tournament,
  title,
  hint,
  looseCharges,
  onClose,
}) {
  const { t } = useTranslation();
  const { categoryNameOf } = useClubFinance();
  const { charges, chargesLoading, chargesError } = useGetFinanceTournamentCharges(tournament?.id);
  // Mismos usuarios que "Generar cobros" (misma clave SWR): el nombre actual de cada jugador. Se
  // espera a que carguen para no mostrar un instante el correo guardado y luego reordenar; si fallan,
  // se pinta con el nombre guardado en el cobro.
  const { users, usersLoading } = useGetUsers(null, false, true);
  const usersById = useMemo(() => new Map(users.map((user) => [user.id, user])), [users]);

  const rows = (looseCharges || charges)
    .map((charge) => ({ charge, payeeName: chargePayeeName(charge, usersById) }))
    .sort((a, b) => a.payeeName.localeCompare(b.payeeName, 'es'));

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>
        {title ||
          t('label_finance_tournament_charges_of', {
            name: tournament.name,
            interpolation: { escapeValue: false },
          })}
      </DialogTitle>
      <DialogContent sx={{ px: { xs: 1, sm: 3 } }}>
        {hint && (
          <Typography variant="body2" sx={{ mb: 2, px: { xs: 2, sm: 0 }, color: 'text.secondary' }}>
            {hint}
          </Typography>
        )}
        {chargesLoading || usersLoading ? (
          <LinearProgress sx={{ my: 4 }} />
        ) : chargesError ? (
          <Typography sx={{ py: 4, textAlign: 'center', color: 'error.main' }}>
            {chargesError.message || t('label_finance_tournament_charges_load_error')}
          </Typography>
        ) : rows.length === 0 ? (
          <Typography sx={{ py: 4, textAlign: 'center', color: 'text.secondary' }}>
            {t('label_finance_tournament_charges_empty')}
          </Typography>
        ) : (
          <TableContainer sx={{ overflowX: 'auto' }}>
            <Table size="small" sx={{ minWidth: 640 }}>
              <TableHead>
                <TableRow>
                  <TableCell>{t('label_finance_tournament_col_player')}</TableCell>
                  <TableCell>{t('label_finance_tournament_col_due')}</TableCell>
                  <TableCell align="right">{t('label_finance_tournament_col_amount')}</TableCell>
                  <TableCell align="right">{t('label_finance_tournament_col_paid')}</TableCell>
                  <TableCell>{t('label_finance_tournament_col_status')}</TableCell>
                  <TableCell sx={{ width: 48 }} />
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map(({ charge, payeeName }) => {
                  const status = chargeStatusOption(charge.status);
                  return (
                    <TableRow key={charge.id} hover>
                      <TableCell>
                        <Typography variant="subtitle2" noWrap>
                          {payeeName || '—'}
                        </Typography>
                        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                          {[categoryNameOf(charge.group), looseCharges && charge.concept]
                            .filter(Boolean)
                            .join(' · ')}
                        </Typography>
                      </TableCell>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>
                        {charge.dueDate ? fDate(charge.dueDate) : '—'}
                      </TableCell>
                      <TableCell align="right">{fCurrency(charge.totalAmount) || '$0'}</TableCell>
                      <TableCell align="right">{fCurrency(chargePaid(charge)) || '$0'}</TableCell>
                      <TableCell>
                        <Label color={status.color}>
                          {status.labelKey ? t(status.labelKey) : status.label}
                        </Label>
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title={t('label_finance_tournament_open_charge')}>
                          <IconButton
                            size="small"
                            component={RouterLink}
                            href={paths.dashboard.admin.invoice.edit(charge.id)}
                          >
                            <Iconify icon="solar:pen-bold" width={18} />
                          </IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </DialogContent>
      <DialogActions>
        <Button variant="contained" onClick={onClose}>
          {t('label_finance_tournament_close')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
