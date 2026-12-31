import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import MenuList from '@mui/material/MenuList';
import MenuItem from '@mui/material/MenuItem';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import InputAdornment from '@mui/material/InputAdornment';

import { fCurrency } from 'src/utils/format-number';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';
import { usePopover, CustomPopover } from 'src/components/custom-popover';

import { lineAmount, roundMoney } from './budget-logic';

// ----------------------------------------------------------------------

// Mientras se escribe el campo puede quedar vacío; solo se avisa con un número válido.
function AmountField({ value, onCommit, ...other }) {
  const [text, setText] = useState(null);
  return (
    <NumberField
      size="small"
      value={text ?? value}
      onChange={(next) => {
        setText(next);
        if (next > 0) onCommit(next);
      }}
      onBlur={() => setText(null)}
      {...other}
    />
  );
}

// Un concepto del plan: cantidad × precio = total. `average` = lo que de verdad se movió al mes.
export function BudgetPlannerRow({
  item,
  line,
  average,
  clubCategory,
  onChange,
  onEdit,
  onArchive,
}) {
  const { t } = useTranslation();
  const menu = usePopover();
  const amount = lineAmount(line);
  const suggested = average > 0 ? roundMoney(average / line.quantity) : 0;
  const differs = suggested > 0 && Math.abs(suggested * line.quantity - amount) > amount * 0.1;

  const setQuantity = (quantity) => onChange({ ...line, quantity: Math.min(quantity, 100000) });
  const act = (action) => () => {
    menu.onClose();
    action();
  };

  return (
    <Box
      sx={{
        py: 1.5,
        gap: 1.5,
        display: 'grid',
        alignItems: 'center',
        gridTemplateColumns: { xs: 'minmax(0,1fr) auto 36px', sm: 'minmax(0,1fr) auto 108px 36px' },
        gridTemplateAreas: {
          xs: '"name total menu" "fields fields fields"',
          sm: '"name fields total menu"',
        },
      }}
    >
      <Box sx={{ gridArea: 'name', minWidth: 0 }}>
        <Stack direction="row" alignItems="center" spacing={1}>
          <Typography variant="subtitle2" noWrap>
            {item.name}
          </Typography>
          {clubCategory && <Label>{clubCategory}</Label>}
        </Stack>
        {differs && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {t('label_budget_average', {
              amount: fCurrency(average, { maximumFractionDigits: 0 }),
            })}{' '}
            <Link
              component="button"
              type="button"
              variant="caption"
              onClick={() => onChange({ ...line, unit_cost: suggested })}
              sx={{ verticalAlign: 'baseline' }}
            >
              {t('label_budget_use')}
            </Link>
          </Typography>
        )}
      </Box>

      <Stack direction="row" alignItems="center" spacing={0.5} sx={{ gridArea: 'fields' }}>
        <IconButton
          size="small"
          disabled={line.quantity <= 1}
          aria-label={t('label_budget_less')}
          onClick={() => setQuantity(line.quantity - 1)}
        >
          <Iconify icon="eva:minus-fill" width={16} />
        </IconButton>
        <AmountField
          value={line.quantity}
          onCommit={setQuantity}
          inputProps={{
            style: { textAlign: 'center', padding: '8px 4px' },
            'aria-label': `${t('label_budget_quantity')}: ${item.name}`,
          }}
          sx={{ width: 48 }}
        />
        <IconButton
          size="small"
          aria-label={t('label_budget_more')}
          onClick={() => setQuantity(line.quantity + 1)}
        >
          <Iconify icon="mingcute:add-line" width={16} />
        </IconButton>
        <Typography variant="body2" sx={{ color: 'text.disabled' }}>
          ×
        </Typography>
        <AmountField
          value={line.unit_cost}
          onCommit={(unitCost) => onChange({ ...line, unit_cost: unitCost })}
          InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
          inputProps={{ 'aria-label': `${t('label_budget_price')}: ${item.name}` }}
          sx={{ ml: 0.5, width: { xs: 'auto', sm: 132 }, flexGrow: { xs: 1, sm: 0 } }}
        />
      </Stack>

      <Typography variant="subtitle2" sx={{ gridArea: 'total', textAlign: 'right' }}>
        {fCurrency(amount)}
      </Typography>

      <IconButton
        size="small"
        sx={{ gridArea: 'menu' }}
        onClick={menu.onOpen}
        aria-label={`${t('label_budget_options')}: ${item.name}`}
      >
        <Iconify icon="eva:more-vertical-fill" />
      </IconButton>

      <CustomPopover open={menu.open} anchorEl={menu.anchorEl} onClose={menu.onClose}>
        <MenuList>
          <MenuItem onClick={act(onEdit)}>
            <Iconify icon="solar:pen-bold" />
            {t('label_budget_item_edit')}
          </MenuItem>
          <MenuItem onClick={act(() => onChange({ ...line, quantity: 0 }))}>
            <Iconify icon="solar:calendar-minimalistic-bold" />
            {t('label_budget_remove_month')}
          </MenuItem>
          <MenuItem onClick={act(onArchive)} sx={{ color: 'error.main' }}>
            <Iconify icon="solar:archive-down-minimlistic-bold" />
            {t('label_budget_item_deactivate')}
          </MenuItem>
        </MenuList>
      </CustomPopover>
    </Box>
  );
}
