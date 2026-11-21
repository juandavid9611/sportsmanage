import { useTheme } from '@emotion/react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import { Checkbox } from '@mui/material';
import Button from '@mui/material/Button';
import Avatar from '@mui/material/Avatar';
import Divider from '@mui/material/Divider';
import MenuList from '@mui/material/MenuList';
import MenuItem from '@mui/material/MenuItem';
import TableRow from '@mui/material/TableRow';
import TableCell from '@mui/material/TableCell';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ListItemText from '@mui/material/ListItemText';

import { useBoolean } from 'src/hooks/use-boolean';

import { fCurrency } from 'src/utils/format-number';
import { fDate, fTime } from 'src/utils/format-time';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { usePopover, CustomPopover } from 'src/components/custom-popover';

import { isPendingReview } from './invoice-list-params';

// ----------------------------------------------------------------------

export function InvoiceTableRow({
  row,
  selected,
  onSelectRow,
  onViewRow,
  onEditRow,
  onDeleteRow,
  onReviewRow,
  isActive,
  isAdminView,
}) {
  const { t } = useTranslation();
  const confirm = useBoolean();

  const theme = useTheme();

  const popover = usePopover();

  // Solo el admin abre el panel de revisión al hacer clic en la fila; el menú de 3 puntos y el checkbox
  // no deben abrirlo.
  const clickable = isAdminView && !!onReviewRow;
  const stopRowClick = (event) => event.stopPropagation();

  // Un usuario sin nombre (pasa en cuentas recién creadas) no debe tumbar toda la lista.
  // `paymentRequestTo` también puede venir nulo. El correo ya se muestra debajo, por eso
  // el nombre visible cae a "Sin nombre" y no al correo.
  const payer = row.paymentRequestTo;
  const payerName = payer?.name || t('unnamed_user');
  const payerInitial = (payer?.name || payer?.email)?.charAt(0).toUpperCase();

  return (
    <>
      <TableRow
        hover
        selected={selected}
        {...(clickable && {
          tabIndex: 0,
          role: 'button',
          onClick: onReviewRow,
          onKeyDown: (event) => {
            if (event.target !== event.currentTarget) return;
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault(); // la barra espaciadora no debe desplazar la página
              onReviewRow();
            }
          },
        })}
        sx={{
          ...(clickable && { cursor: 'pointer' }),
          ...(isActive && { bgcolor: (muiTheme) => muiTheme.palette.action.selected }),
        }}
      >
        <TableCell align="right" sx={{ px: 0 }} onClick={stopRowClick}>
          {isAdminView ? (
            <IconButton color={popover.open ? 'inherit' : 'default'} onClick={popover.onOpen}>
              <Iconify icon="eva:more-vertical-fill" />
            </IconButton>
          ) : (
            <IconButton onClick={onEditRow} sx={{ px: 2.5 }}>
              <Iconify icon="lets-icons:upload-fill" />
            </IconButton>
          )}
        </TableCell>

        {isAdminView && (
          <TableCell>
            <Stack spacing={2} direction="row" alignItems="center">
              <Avatar alt={payerName}>{payerInitial}</Avatar>

              <ListItemText
                disableTypography
                primary={
                  <Typography variant="body2" noWrap>
                    {payerName}
                  </Typography>
                }
                secondary={
                  <Typography variant="caption" noWrap>
                    {payer?.email}
                  </Typography>
                }
              />
            </Stack>
          </TableCell>
        )}

        <TableCell>{fCurrency(row.totalAmount)}</TableCell>

        <TableCell>
          <Stack
            direction="row"
            alignItems="center"
            spacing={0.75}
            sx={{ flexWrap: 'wrap', gap: 0.5 }}
          >
            <Label
              variant="soft"
              color={
                (row.status === 'paid' && 'success') ||
                (row.status === 'pending' && 'warning') ||
                (row.status === 'overdue' && 'error') ||
                (row.status === 'approval_pending' && 'secondary') ||
                (row.status === 'partial' && 'info') ||
                'default'
              }
            >
              {t(row.status)}
            </Label>

            {isAdminView && isPendingReview(row) && (
              <Label
                variant="filled"
                color="warning"
                startIcon={<Iconify icon="solar:file-corrupted-bold-duotone" width={16} />}
              >
                {t('label_review_chip')}
              </Label>
            )}
          </Stack>
        </TableCell>

        <TableCell>
          <ListItemText
            primary={row.concept}
            secondary={row.description}
            primaryTypographyProps={{ typography: 'body2', noWrap: true }}
            secondaryTypographyProps={{
              mt: 0.5,
              component: 'span',
              typography: 'caption',
              noWrap: true,
            }}
          />
        </TableCell>

        <TableCell>
          <ListItemText
            primary={fDate(row.dueDate)}
            secondary={fTime(row.dueDate)}
            primaryTypographyProps={{ typography: 'body2', noWrap: true }}
            secondaryTypographyProps={{ mt: 0.5, component: 'span', typography: 'caption' }}
          />
        </TableCell>
        <TableCell padding="checkbox" onClick={stopRowClick}>
          <Checkbox
            checked={selected}
            onClick={onSelectRow}
            inputProps={{ id: `row-checkbox-${row.id}`, 'aria-label': t('label_row_checkbox') }}
          />
        </TableCell>
      </TableRow>

      <CustomPopover
        open={popover.open}
        anchorEl={popover.anchorEl}
        onClose={popover.onClose}
        slotProps={{ arrow: { placement: 'right-top' } }}
      >
        <MenuList>
          <MenuItem
            onClick={() => {
              onEditRow();
              popover.onClose();
            }}
          >
            <Iconify icon="solar:pen-bold" />
            {t('edit')}
          </MenuItem>

          <Divider sx={{ borderStyle: 'dashed' }} />

          <MenuItem
            onClick={() => {
              confirm.onTrue();
              popover.onClose();
            }}
            sx={{ color: 'error.main' }}
          >
            <Iconify icon="solar:trash-bin-trash-bold" />
            {t('delete')}
          </MenuItem>
        </MenuList>
      </CustomPopover>

      <ConfirmDialog
        open={confirm.value}
        onClose={confirm.onFalse}
        title={t('delete')}
        content={`${t('delete_confirmation')} ${t('delete_confirmation_payment')}`}
        action={
          <Button variant="contained" color="error" onClick={onDeleteRow}>
            {t('delete')}
          </Button>
        }
      />
    </>
  );
}
