import { useTranslation } from 'react-i18next';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import TableRow from '@mui/material/TableRow';
import TableCell from '@mui/material/TableCell';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';
import { isAccountActive } from 'src/utils/bank-account';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------
// Una cuenta del club. Desactivada se ve atenuada, con la etiqueta "Inactiva" y el botón para reactivarla (la API ya
// lo permitía con PUT is_active=true; la pantalla no lo ofrecía). Una fila vieja sin `is_active` cuenta como activa
// (`isAccountActive`), igual que en la API.

export function BankAccountTableRow({ account, onEdit, onDeactivate, onReactivate, onAdjust }) {
  const { t } = useTranslation();
  const active = isAccountActive(account);
  const dim = { opacity: active ? 1 : 0.5 };

  return (
    <TableRow hover>
      <TableCell sx={dim}>
        <Stack direction="row" alignItems="center" spacing={1}>
          <Typography variant="subtitle2">{account.name}</Typography>
          {!active && (
            <Label variant="soft" color="default">
              {t('label_account_inactive')}
            </Label>
          )}
        </Stack>
      </TableCell>

      <TableCell sx={dim}>
        <Chip size="small" variant="soft" label={t(`label_account_type_${account.type}`)} />
      </TableCell>

      <TableCell align="right" sx={dim}>
        <Typography
          variant="subtitle2"
          sx={{ color: account.balance < 0 ? 'error.main' : 'text.primary' }}
        >
          {fCurrency(account.balance)}
        </Typography>
      </TableCell>

      <TableCell align="right">
        <Stack direction="row" justifyContent="flex-end">
          <Tooltip title={t('label_account_movements')}>
            <IconButton onClick={onAdjust}>
              <Iconify icon="solar:wallet-money-bold" />
            </IconButton>
          </Tooltip>

          <Tooltip title={t('label_edit_account')}>
            <IconButton onClick={onEdit}>
              <Iconify icon="solar:pen-bold" />
            </IconButton>
          </Tooltip>

          {active ? (
            <Tooltip title={t('label_deactivate_account')}>
              <IconButton color="error" onClick={onDeactivate}>
                <Iconify icon="solar:trash-bin-trash-bold" />
              </IconButton>
            </Tooltip>
          ) : (
            <Tooltip title={t('label_reactivate_account')}>
              <IconButton color="success" onClick={onReactivate}>
                <Iconify icon="solar:restart-bold" />
              </IconButton>
            </Tooltip>
          )}
        </Stack>
      </TableCell>
    </TableRow>
  );
}
