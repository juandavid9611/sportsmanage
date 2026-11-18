import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Checkbox from '@mui/material/Checkbox';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { fCurrency } from 'src/utils/format-number';

import { Label } from 'src/components/label';
import { NumberField } from 'src/components/number-input';

// ----------------------------------------------------------------------
// Fila de un ítem en "Presupuesto del mes": casilla para incluirlo, cantidad y, si está incluido,
// presupuestado vs gastado con su barra de progreso.

function Figure({ label, value, color }) {
  return (
    <Stack spacing={0.25} sx={{ minWidth: 96 }}>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Typography variant="subtitle2" sx={{ color, whiteSpace: 'nowrap' }}>
        {fCurrency(value)}
      </Typography>
    </Stack>
  );
}

export function BudgetItemRow({ item, status, categoryLabel, onToggle, onChangeQuantity }) {
  const { t } = useTranslation();
  const included = !!status;

  return (
    <Stack spacing={1.25} sx={{ py: 2 }}>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        alignItems={{ md: 'center' }}
        spacing={{ xs: 1.5, md: 2 }}
      >
        <Stack direction="row" alignItems="center" sx={{ flex: 1, minWidth: 0 }}>
          <Checkbox
            checked={included}
            // Un ítem desactivado solo se muestra como histórico: no se puede volver a marcar.
            disabled={!item.is_active && !included}
            onChange={(event) => onToggle(item.id, event.target.checked)}
            inputProps={{ 'aria-label': item.name }}
          />
          <Box sx={{ minWidth: 0 }}>
            <Stack direction="row" alignItems="center" spacing={1}>
              <Typography variant="subtitle2" noWrap>
                {item.name}
              </Typography>
              {!item.is_active && <Label variant="soft">{t('label_budget_item_inactive')}</Label>}
              {categoryLabel && (
                <Label variant="soft" color="default">
                  {categoryLabel}
                </Label>
              )}
            </Stack>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {item.category} · {fCurrency(item.unit_cost)}
            </Typography>
          </Box>
        </Stack>

        {included && (
          <Stack
            direction="row"
            alignItems="center"
            spacing={{ xs: 2, md: 3 }}
            sx={{ pl: { xs: 5, md: 0 } }}
          >
            <NumberField
              size="small"
              label={t('label_budget_quantity')}
              value={status.quantity}
              onChange={(value) => onChangeQuantity(item.id, value)}
              inputProps={{ style: { textAlign: 'right' } }}
              sx={{ width: 96 }}
            />
            <Figure label={t('label_budget_budgeted')} value={status.budgeted} />
            <Figure label={t('label_budget_spent')} value={status.spent} />
            <Figure
              label={t(status.over ? 'label_budget_over' : 'label_budget_remaining')}
              value={Math.abs(status.remaining)}
              color={status.over ? 'error.main' : 'success.main'}
            />
          </Stack>
        )}
      </Stack>

      {included && (
        <Box sx={{ pl: { xs: 5, md: 6 } }}>
          <LinearProgress
            variant="determinate"
            value={status.progress}
            color={status.over ? 'error' : 'primary'}
            sx={{ height: 6, borderRadius: 1 }}
          />
          {status.spentQuantity > 0 && (
            <Typography
              variant="caption"
              sx={{
                mt: 0.5,
                display: 'block',
                color: status.spentQuantity !== status.quantity ? 'warning.main' : 'text.secondary',
              }}
            >
              {t('label_budget_spent_quantity', {
                spent: status.spentQuantity,
                planned: status.quantity,
              })}
            </Typography>
          )}
        </Box>
      )}
    </Stack>
  );
}
