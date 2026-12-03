import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Avatar from '@mui/material/Avatar';
import Tooltip from '@mui/material/Tooltip';
import MenuList from '@mui/material/MenuList';
import MenuItem from '@mui/material/MenuItem';
import TableRow from '@mui/material/TableRow';
import Checkbox from '@mui/material/Checkbox';
import TableCell from '@mui/material/TableCell';
import IconButton from '@mui/material/IconButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { useBoolean } from 'src/hooks/use-boolean';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { usePopover, CustomPopover } from 'src/components/custom-popover';

import { UserCategoryChips } from './user-category-chips';
import { UserQuickEditForm } from './user-quick-edit-form';
import { UserMembershipsDialog } from './user-memberships-dialog';

const ROLE_COLORS = {
  admin: 'info',
  user: 'default',
  team_owner: 'warning',
  coach: 'success',
};

// ----------------------------------------------------------------------

export function UserTableRow({
  row,
  selected,
  onEditRow,
  onSelectRow,
  onDeleteRow,
  teamName,
  isTournamentAccount,
  workspacesById,
}) {
  const confirm = useBoolean();
  const popover = usePopover();
  const quickEdit = useBoolean();
  const membershipsDialog = useBoolean();
  const router = useRouter();

  const { t } = useTranslation();

  const role = row.role || 'user';

  return (
    <>
      <TableRow hover selected={selected} aria-checked={selected} tabIndex={-1}>
        <TableCell padding="checkbox">
          <Checkbox id={row.id} checked={selected} onClick={onSelectRow} />
        </TableCell>

        <TableCell>
          <Stack spacing={2} direction="row" alignItems="center">
            <Avatar alt={row.name} src={row.avatarUrl} />

            <Stack sx={{ typography: 'body2', flex: '1 1 auto', alignItems: 'flex-start' }}>
              <Link color="inherit" onClick={onEditRow} sx={{ cursor: 'pointer' }}>
                {row.name}
              </Link>
              <Box component="span" sx={{ color: 'text.disabled' }}>
                {row.email}
              </Box>
            </Stack>
          </Stack>
        </TableCell>

        {workspacesById && (
          <TableCell sx={{ display: { xs: 'none', sm: 'table-cell' } }}>
            <UserCategoryChips memberships={row.memberships} workspacesById={workspacesById} />
          </TableCell>
        )}

        {!isTournamentAccount && (
          <TableCell sx={{ whiteSpace: 'nowrap' }}>{row.phoneNumber}</TableCell>
        )}

        {isTournamentAccount ? (
          <TableCell sx={{ whiteSpace: 'nowrap' }}>{teamName || '—'}</TableCell>
        ) : (
          <>
            <TableCell sx={{ whiteSpace: 'nowrap' }}>{t(row.identityCardNumber)}</TableCell>

            <TableCell sx={{ whiteSpace: 'nowrap' }}>{t(row.shirtNumber)}</TableCell>

            <TableCell sx={{ whiteSpace: 'nowrap' }}>{row.eps}</TableCell>
          </>
        )}

        <TableCell>
          <Label variant="soft" color={ROLE_COLORS[role] || 'default'}>
            {t(role)}
          </Label>
        </TableCell>

        <TableCell>
          <Label
            variant="soft"
            color={
              (row.status === 'disabled' && 'error') ||
              (row.confirmationStatus === 'confirmed' && 'success') ||
              (row.confirmationStatus === 'pending' && 'warning') ||
              'default'
            }
          >
            {t(row.status === 'disabled' ? row.status : row.confirmationStatus)}
          </Label>
        </TableCell>

        <TableCell>
          <Stack direction="row" alignItems="center">
            <Tooltip title={t('label_quick_edit')} placement="top" arrow>
              <IconButton
                color={quickEdit.value ? 'inherit' : 'default'}
                onClick={quickEdit.onTrue}
              >
                <Iconify icon="solar:pen-bold" />
              </IconButton>
            </Tooltip>

            <IconButton color={popover.open ? 'inherit' : 'default'} onClick={popover.onOpen}>
              <Iconify icon="eva:more-vertical-fill" />
            </IconButton>
          </Stack>
        </TableCell>
      </TableRow>

      <UserQuickEditForm currentUser={row} open={quickEdit.value} onClose={quickEdit.onFalse} />

      <UserMembershipsDialog
        user={row}
        open={membershipsDialog.value}
        onClose={membershipsDialog.onFalse}
      />

      <CustomPopover
        open={popover.open}
        anchorEl={popover.anchorEl}
        onClose={popover.onClose}
        slotProps={{ arrow: { placement: 'right-top' } }}
      >
        <MenuList>
          <MenuItem
            onClick={() => {
              membershipsDialog.onTrue();
              popover.onClose();
            }}
          >
            <Iconify icon="solar:users-group-rounded-bold" />
            {t('manage_memberships')}
          </MenuItem>

          <MenuItem
            onClick={() => {
              onEditRow();
              popover.onClose();
            }}
          >
            <Iconify icon="solar:pen-bold" />
            {t('edit')}
          </MenuItem>

          {!isTournamentAccount && (
            <MenuItem
              onClick={() => {
                popover.onClose();
                router.push(paths.dashboard.career.user(row.id));
              }}
            >
              <Iconify icon="solar:cup-star-bold" />
              {t('career_title')}
            </MenuItem>
          )}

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
        content={`${t('delete_confirmation')}, ${t('delete_confirmation_2')}`}
        action={
          <Button variant="contained" color="error" onClick={onDeleteRow}>
            {t('delete')}
          </Button>
        }
      />
    </>
  );
}
