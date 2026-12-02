import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Divider from '@mui/material/Divider';
import TableRow from '@mui/material/TableRow';
import TableCell from '@mui/material/TableCell';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';
import { showsStock } from 'src/utils/product-stock';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { lineSavings } from './checkout-savings';
import { JerseyNumberPicker } from '../product/jersey-number-picker';
import { ComboSelectionsSummary } from '../product/product-combo-form';
import { IncrementerButton } from '../product/components/incrementer-button';

// ----------------------------------------------------------------------

// `jersey` = { board, loading, error, blocked, workspaceName } for a combo line (its shirt number).
export function CheckoutCartProduct({
  row,
  jersey,
  onDelete,
  onDecrease,
  onIncrease,
  onChangeJerseyNumber,
}) {
  const { t } = useTranslation();
  return (
    <TableRow>
      <TableCell>
        <Stack spacing={2} direction="row" alignItems="center">
          <Avatar
            variant="rounded"
            alt={row.name}
            src={row.coverUrl}
            sx={{ width: 64, height: 64 }}
          />

          <Stack spacing={0.5}>
            <Typography noWrap variant="subtitle2" sx={{ maxWidth: 240 }}>
              {row.name}
            </Typography>

            <Stack
              direction="row"
              alignItems="center"
              sx={{ typography: 'body2', color: 'text.secondary' }}
            >
              {!!row.size && (
                <>
                  {t('label_size_lowercase')}: <Label sx={{ ml: 0.5 }}> {row.size} </Label>
                </>
              )}
              {!!row.size && !!row.colors?.length && (
                <Divider orientation="vertical" sx={{ mx: 1, height: 16 }} />
              )}
              {!!row.colors?.length && (
                <>
                  {t('label_jersey_location_lowercase')}:{' '}
                  <Label sx={{ ml: 0.5 }}>{row.colors[0]}</Label>
                </>
              )}
            </Stack>

            {/* The selector shows the number; an old cart's typed uniform number is not repeated. */}
            {!!row.comboSummary && (
              <ComboSelectionsSummary summary={row.comboSummary} jerseyNumber={null} />
            )}

            {/* A missing number is announced once, by the cart's alert; the line only flags a blocked one. */}
            {!!row.lineId && jersey && (
              <JerseyNumberPicker
                value={row.jerseyNumber}
                blocked={jersey.blocked}
                board={jersey.board}
                loading={jersey.loading}
                error={jersey.error}
                workspaceName={jersey.workspaceName}
                noWorkspace={jersey.noWorkspace}
                onChange={(number) => {
                  const errorKey = onChangeJerseyNumber?.(number);
                  if (errorKey) toast.error(t(errorKey, { number }));
                }}
              />
            )}
          </Stack>
        </Stack>
      </TableCell>

      <TableCell>
        {lineSavings(row) > 0 && (
          <Box
            component="span"
            sx={{ display: 'block', color: 'text.disabled', textDecoration: 'line-through' }}
          >
            {fCurrency(row.originalPrice)}
          </Box>
        )}
        {fCurrency(row.price)}
        {lineSavings(row) > 0 && (
          <Label color="success" sx={{ display: 'flex', width: 'fit-content', mt: 0.5 }}>
            {t('label_checkout_you_save', { amount: fCurrency(lineSavings(row)) })}
          </Label>
        )}
      </TableCell>

      <TableCell>
        <Box sx={{ width: 88, textAlign: 'right' }}>
          {/* A combo is one line per combo (own sizes and name): its quantity is always 1. */}
          <IncrementerButton
            quantity={row.quantity}
            onDecrease={onDecrease}
            onIncrease={onIncrease}
            disabledDecrease={row.quantity <= 1 || !!row.lineId}
            disabledIncrease={row.quantity >= row.available || !!row.lineId}
          />

          {showsStock(row.available) && (
            <Typography variant="caption" component="div" sx={{ color: 'text.secondary', mt: 1 }}>
              {t('label_available_lowercase')}: {row.available}
            </Typography>
          )}
        </Box>
      </TableCell>

      <TableCell align="right">{fCurrency(row.price * row.quantity)}</TableCell>

      <TableCell align="right" sx={{ px: 1 }}>
        <IconButton onClick={onDelete}>
          <Iconify icon="solar:trash-bin-trash-bold" />
        </IconButton>
      </TableCell>
    </TableRow>
  );
}
