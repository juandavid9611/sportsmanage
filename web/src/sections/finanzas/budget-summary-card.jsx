import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';

import { fPercent, fCurrency } from 'src/utils/format-number';

import { CLUB_BLOCKS } from './budget-logic';
import { BLOCK_COLORS } from './budget-labels';

// ----------------------------------------------------------------------
// El plan en un vistazo: cuánto queda (o falta) y cómo se reparte. Cambia mientras se edita.

function balanceText({ income, expense }) {
  if (!income) return 'label_budget_no_income';
  if (income < expense) return 'label_budget_short';
  return 'label_budget_left';
}

const balanceColor = ({ income, expense }) => {
  if (!income) return 'text.primary';
  return income < expense ? 'error.main' : 'success.main';
};

const balance = ({ income, expense }) => (income ? Math.abs(income - expense) : expense);

export function BudgetSplitBar({ totals, blocks = CLUB_BLOCKS, height = 12 }) {
  const { t } = useTranslation();
  // Si el plan se pasa de lo que entra, la barra se llena con el gasto.
  const base = Math.max(totals.income, totals.expense);
  return (
    <Stack
      direction="row"
      sx={{
        gap: '2px',
        height,
        borderRadius: 1,
        overflow: 'hidden',
        bgcolor: 'background.neutral',
      }}
    >
      {blocks
        .filter((block) => totals.blocks[block.id] > 0)
        .map((block) => (
          <Tooltip
            key={block.id}
            title={`${t(`label_budget_block_${block.id}`)}: ${fCurrency(totals.blocks[block.id])}`}
          >
            <Box
              sx={{
                bgcolor: BLOCK_COLORS[block.id],
                transition: 'width .25s ease',
                width: `${(totals.blocks[block.id] / base) * 100}%`,
              }}
            />
          </Tooltip>
        ))}
    </Stack>
  );
}

export function BudgetSummaryCard({ title, totals, blocks = CLUB_BLOCKS, caption, children }) {
  const { t } = useTranslation();

  const row = (label, amount, extra) => (
    <Stack direction="row" alignItems="center" spacing={1}>
      {extra?.color && (
        <Box
          sx={{ width: 10, height: 10, borderRadius: 0.5, flexShrink: 0, bgcolor: extra.color }}
        />
      )}
      <Typography
        variant={extra?.color ? 'body2' : 'subtitle2'}
        sx={{ flexGrow: 1, color: extra?.color ? 'text.secondary' : 'text.primary' }}
      >
        {label}
      </Typography>
      {extra?.color && totals.expense > 0 && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {fPercent((amount / totals.expense) * 100, { maximumFractionDigits: 0 })}
        </Typography>
      )}
      <Typography variant="subtitle2" sx={{ flexShrink: 0, minWidth: 92, textAlign: 'right' }}>
        {fCurrency(amount)}
      </Typography>
    </Stack>
  );

  return (
    <Card sx={{ p: 3 }}>
      <Typography variant="overline" sx={{ color: 'text.secondary' }}>
        {title}
      </Typography>
      <Typography variant="body2" sx={{ mt: 1.5, color: 'text.secondary' }}>
        {t(balanceText(totals))}
      </Typography>
      <Typography
        variant="h3"
        aria-live="polite"
        sx={{ mb: 2, color: balanceColor(totals), wordBreak: 'break-word' }}
      >
        {fCurrency(balance(totals))}
      </Typography>

      <BudgetSplitBar totals={totals} blocks={blocks} />

      <Stack spacing={1.25} sx={{ mt: 2.5 }}>
        {row(t('label_budget_in'), totals.income)}
        {row(t('label_budget_out'), totals.expense)}
        <Divider sx={{ borderStyle: 'dashed' }} />
        {blocks.map((block) => (
          <Box key={block.id}>
            {row(t(`label_budget_block_${block.id}`), totals.blocks[block.id], {
              color: BLOCK_COLORS[block.id],
            })}
          </Box>
        ))}
      </Stack>

      {caption && (
        <Typography
          variant="body2"
          sx={{ mt: 2.5, p: 1.5, borderRadius: 1, bgcolor: 'background.neutral' }}
        >
          {caption}
        </Typography>
      )}

      {children && (
        <Stack spacing={1.5} sx={{ mt: 2.5 }}>
          {children}
        </Stack>
      )}
    </Card>
  );
}

// Franja que acompaña al bajar en el celular.
export function BudgetSummaryStrip({ totals, blocks }) {
  const { t } = useTranslation();
  return (
    <Card
      sx={{
        px: 2,
        py: 1.5,
        zIndex: 9,
        position: 'sticky',
        display: { md: 'none' },
        top: 'calc(var(--layout-header-mobile-height, 64px) + 8px)',
      }}
    >
      <Stack direction="row" justifyContent="space-between" alignItems="baseline" sx={{ mb: 1 }}>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {t(balanceText(totals))}
        </Typography>
        <Typography variant="h6" sx={{ color: balanceColor(totals) }}>
          {fCurrency(balance(totals))}
        </Typography>
      </Stack>
      <BudgetSplitBar totals={totals} blocks={blocks} height={8} />
    </Card>
  );
}
