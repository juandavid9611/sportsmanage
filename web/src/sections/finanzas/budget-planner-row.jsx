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

import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';
import { usePopover, CustomPopover } from 'src/components/custom-popover';

import { lineAmount, roundMoney } from './budget-logic';

// ----------------------------------------------------------------------

// Mientras se escribe el campo puede quedar vacío; solo se avisa con un número válido.
function AmountField({ value, onCommit, allowZero, ...other }) {
  const [text, setText] = useState(null);
  return (
    <NumberField
      size="small"
      value={text ?? value}
      onChange={(next) => {
        setText(next);
        if (next > 0 || allowZero) onCommit(next);
      }}
      onBlur={() => setText(null)}
      {...other}
    />
  );
}

// "Dato de referencia. Usar"
export function RowHint({ text, onUse }) {
  const { t } = useTranslation();
  return (
    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
      {text}{' '}
      <Link
        component="button"
        type="button"
        variant="caption"
        onClick={onUse}
        sx={{ verticalAlign: 'baseline' }}
      >
        {t('label_budget_use')}
      </Link>
    </Typography>
  );
}

// Una línea de un presupuesto (del club o de un torneo): cantidad × precio = total.
// `quantityField` reemplaza el contador; `actions` = [{ icon, label, onClick, href, danger }].
export function PlanRow({
  name,
  tag,
  hint,
  line,
  allowZero,
  quantityField,
  actions = [],
  onChange,
}) {
  const { t } = useTranslation();
  const menu = usePopover();
  const setQuantity = (quantity) => onChange({ ...line, quantity: Math.min(quantity, 100000) });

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
          <Typography variant="subtitle2" noWrap title={name}>
            {name}
          </Typography>
          {tag && <Label>{tag}</Label>}
        </Stack>
        {hint}
      </Box>

      <Stack direction="row" alignItems="center" spacing={0.5} sx={{ gridArea: 'fields' }}>
        {quantityField || (
          <>
            <IconButton
              size="small"
              disabled={line.quantity <= (allowZero ? 0 : 1)}
              aria-label={t('label_budget_less')}
              onClick={() => setQuantity(line.quantity - 1)}
            >
              <Iconify icon="eva:minus-fill" width={16} />
            </IconButton>
            <AmountField
              value={line.quantity}
              allowZero={allowZero}
              onCommit={setQuantity}
              inputProps={{
                style: { textAlign: 'center', padding: '8px 4px' },
                'aria-label': `${t('label_budget_quantity')}: ${name}`,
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
          </>
        )}
        <AmountField
          value={line.unit_cost}
          allowZero={allowZero}
          onCommit={(unitCost) => onChange({ ...line, unit_cost: unitCost })}
          InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
          inputProps={{ 'aria-label': `${t('label_budget_price')}: ${name}` }}
          sx={{ ml: 0.5, width: { xs: 'auto', sm: 132 }, flexGrow: { xs: 1, sm: 0 } }}
        />
      </Stack>

      <Typography variant="subtitle2" sx={{ gridArea: 'total', textAlign: 'right' }}>
        {fCurrency(lineAmount(line))}
      </Typography>

      {actions.length > 0 && (
        <IconButton
          size="small"
          sx={{ gridArea: 'menu' }}
          onClick={menu.onOpen}
          aria-label={`${t('label_budget_options')}: ${name}`}
        >
          <Iconify icon="eva:more-vertical-fill" />
        </IconButton>
      )}

      <CustomPopover open={menu.open} anchorEl={menu.anchorEl} onClose={menu.onClose}>
        <MenuList>
          {actions.map((action) => (
            <MenuItem
              key={action.label}
              {...(action.href && { component: RouterLink, href: action.href })}
              onClick={() => {
                menu.onClose();
                action.onClick?.();
              }}
              sx={{ color: action.danger ? 'error.main' : undefined }}
            >
              <Iconify icon={action.icon} />
              {action.label}
            </MenuItem>
          ))}
        </MenuList>
      </CustomPopover>
    </Box>
  );
}

// Concepto del presupuesto del club. `average` = lo que de verdad se movió al mes.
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
  const amount = lineAmount(line);
  const suggested = average > 0 ? roundMoney(average / line.quantity) : 0;
  const differs = suggested > 0 && Math.abs(suggested * line.quantity - amount) > amount * 0.1;

  return (
    <PlanRow
      name={item.name}
      tag={clubCategory}
      line={line}
      onChange={onChange}
      hint={
        differs && (
          <RowHint
            text={t('label_budget_average', {
              amount: fCurrency(average, { maximumFractionDigits: 0 }),
            })}
            onUse={() => onChange({ ...line, unit_cost: suggested })}
          />
        )
      }
      actions={[
        { icon: 'solar:pen-bold', label: t('label_budget_item_edit'), onClick: onEdit },
        {
          icon: 'solar:calendar-minimalistic-bold',
          label: t('label_budget_remove_month'),
          onClick: () => onChange({ ...line, quantity: 0 }),
        },
        {
          icon: 'solar:archive-down-minimlistic-bold',
          label: t('label_budget_item_deactivate'),
          onClick: onArchive,
          danger: true,
        },
      ]}
    />
  );
}
