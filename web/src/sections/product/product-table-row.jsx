import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Switch from '@mui/material/Switch';
import ListItemText from '@mui/material/ListItemText';
import LinearProgress from '@mui/material/LinearProgress';

import { fCurrency } from 'src/utils/format-number';
import { fTime, fDate } from 'src/utils/format-time';
import { showsStock } from 'src/utils/product-stock';

import { Label } from 'src/components/label';

// ----------------------------------------------------------------------

const PUBLISH_LABEL = {
  published: 'label_published',
  draft: 'draft',
};

const INVENTORY_TYPE_LABEL = {
  'in stock': 'label_in_stock',
  'low stock': 'label_low_stock',
  'out of stock': 'label_out_of_stock',
};

export function RenderCellPrice({ params }) {
  return fCurrency(params.row.price);
}

// ----------------------------------------------------------------------

// Published / draft, switchable from the list (a draft is not shown in the shop).
export function RenderCellPublish({ params, onToggle, busy = false }) {
  const { t } = useTranslation();
  const published = params.row.publish === 'published';
  return (
    <Stack direction="row" alignItems="center" spacing={0.5}>
      <Switch
        size="small"
        checked={published}
        disabled={busy || !onToggle}
        onClick={(event) => event.stopPropagation()}
        onChange={(event) => onToggle?.(params.row, event.target.checked)}
        inputProps={{ 'aria-label': t('label_publish') }}
      />
      <Label variant="soft" color={(published && 'info') || 'default'}>
        {t(PUBLISH_LABEL[params.row.publish] || params.row.publish)}
      </Label>
    </Stack>
  );
}

// ----------------------------------------------------------------------

export function RenderCellCreatedAt({ params }) {
  return (
    <Stack spacing={0.5}>
      <Box component="span">{fDate(params.row.createdAt)}</Box>
      <Box component="span" sx={{ typography: 'caption', color: 'text.secondary' }}>
        {fTime(params.row.createdAt)}
      </Box>
    </Stack>
  );
}

// ----------------------------------------------------------------------

export function RenderCellStock({ params }) {
  const { t } = useTranslation();
  return (
    <Stack justifyContent="center" sx={{ typography: 'caption', color: 'text.secondary' }}>
      <LinearProgress
        value={(params.row.available * 100) / params.row.quantity}
        variant="determinate"
        color={
          (params.row.inventoryType === 'out of stock' && 'error') ||
          (params.row.inventoryType === 'low stock' && 'warning') ||
          'success'
        }
        sx={{ mb: 1, width: 1, height: 6, maxWidth: 80 }}
      />
      {!!params.row.available && showsStock(params.row.available) && params.row.available}{' '}
      {t(INVENTORY_TYPE_LABEL[params.row.inventoryType] || params.row.inventoryType)}
    </Stack>
  );
}

// ----------------------------------------------------------------------

export function RenderCellProduct({ params, onViewRow }) {
  return (
    <Stack direction="row" alignItems="center" sx={{ py: 2, width: 1 }}>
      <Avatar
        alt={params.row.name}
        src={params.row.coverUrl}
        variant="rounded"
        sx={{ width: 64, height: 64, mr: 2 }}
      />

      <ListItemText
        disableTypography
        primary={
          <Link
            noWrap
            color="inherit"
            variant="subtitle2"
            onClick={onViewRow}
            sx={{ cursor: 'pointer' }}
          >
            {params.row.name}
          </Link>
        }
        secondary={
          <Box component="div" sx={{ typography: 'body2', color: 'text.disabled' }}>
            {params.row.category}
          </Box>
        }
        sx={{ display: 'flex', flexDirection: 'column' }}
      />
    </Stack>
  );
}
