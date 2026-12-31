import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { Iconify } from 'src/components/iconify';

import { INCOME_CATEGORIES } from './income-logic';
import { blockOf, PLAYER_CHARGES } from './budget-logic';
import { BudgetCategoryCard } from './budget-category-card';
import { BLOCK_COLORS, categoryLabel } from './budget-labels';
import { chargesLink, incomesLink, expensesLink } from './finance-summary-params';

// ----------------------------------------------------------------------
// "¿Cómo vamos?": lo planeado contra lo que de verdad entró y salió. Todo movimiento del mes cuenta en su
// categoría, esté o no ligado a un concepto.

function StatCard({ icon, color, label, value, valueColor, caption, progress, over }) {
  return (
    <Card sx={{ p: 2.5 }}>
      <Stack direction="row" alignItems="center" spacing={1}>
        <Iconify icon={icon} width={22} sx={{ color }} />
        <Typography variant="subtitle2" sx={{ color: 'text.secondary' }}>
          {label}
        </Typography>
      </Stack>
      <Typography variant="h4" sx={{ my: 1, color: valueColor, wordBreak: 'break-word' }}>
        {value}
      </Typography>
      {progress !== undefined && (
        <LinearProgress
          variant="determinate"
          value={progress}
          color={over ? 'error' : 'primary'}
          sx={{ mb: 1, height: 6, borderRadius: 1 }}
        />
      )}
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {caption}
      </Typography>
    </Card>
  );
}

export function BudgetTracking({ expense, income, expectedIncome, range, categoryId, onPlan }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState({});
  const toggle = (key) => () => setOpen((prev) => ({ ...prev, [key]: !prev[key] }));

  const real = income.totals.actual - expense.totals.actual;
  const expected = expectedIncome - expense.totals.planned;
  const over = expense.categories.filter((row) => row.planned > 0 && row.over);
  const unplanned = expense.categories.filter((row) => !row.planned);

  const detailLink = (side, category) => {
    const filters = { ...range, categoryId };
    if (side === 'expense') return expensesLink({ ...filters, tipo: category });
    if (category === PLAYER_CHARGES) return chargesLink(filters);
    return incomesLink({
      ...filters,
      tipo: INCOME_CATEGORIES.includes(category) ? category : undefined,
    });
  };

  const renderCategory = (side, row) => {
    const key = `${side}|${row.category}`;
    const isExpense = side === 'expense';
    const alert = isExpense && row.over;
    let caption = t('label_budget_unplanned');
    if (row.planned > 0) {
      if (isExpense) {
        caption = t(row.over ? 'label_budget_over_by' : 'label_budget_available', {
          amount: fCurrency(Math.abs(row.remaining)),
        });
      } else {
        caption =
          row.remaining > 0
            ? t('label_budget_to_collect', { amount: fCurrency(row.remaining) })
            : t('label_budget_income_done');
      }
    }

    return (
      <BudgetCategoryCard
        key={key}
        category={row.category}
        title={categoryLabel(t, row.category)}
        color={isExpense ? BLOCK_COLORS[blockOf(row.category)] : 'success.main'}
        caption={
          <Box component="span" sx={{ color: alert ? 'error.main' : 'text.secondary' }}>
            {caption}
          </Box>
        }
        value={
          <>
            <Typography variant="subtitle1">{fCurrency(row.actual)}</Typography>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_budget_of', { amount: fCurrency(row.planned) })}
            </Typography>
          </>
        }
        bar={
          <LinearProgress
            variant="determinate"
            value={row.progress}
            color={(alert && 'error') || (isExpense ? 'primary' : 'success')}
            sx={{ mt: 1.5, height: 6, borderRadius: 1 }}
          />
        }
        open={!!open[key]}
        onToggle={toggle(key)}
      >
        <Divider sx={{ borderStyle: 'dashed' }} />
        <Stack divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
          {row.concepts.map((concept) => (
            <Stack
              key={concept.item.id}
              direction="row"
              alignItems="center"
              spacing={1}
              sx={{ py: 1.25 }}
            >
              <Typography variant="body2" sx={{ flexGrow: 1, minWidth: 0 }}>
                {concept.item.name}
              </Typography>
              <Stack
                direction={{ xs: 'column', sm: 'row' }}
                columnGap={1}
                sx={{ textAlign: 'right' }}
              >
                <Typography
                  variant="subtitle2"
                  sx={{ color: isExpense && concept.over ? 'error.main' : 'text.primary' }}
                >
                  {fCurrency(concept.actual)}
                </Typography>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t('label_budget_of', { amount: fCurrency(concept.planned) })}
                </Typography>
              </Stack>
              {isExpense && (
                <Tooltip title={t('label_budget_register_expense')}>
                  <IconButton
                    size="small"
                    component={RouterLink}
                    href={`${paths.dashboard.finanzas.new}?budget_item_id=${concept.item.id}&mes=${range.from.slice(0, 7)}`}
                    aria-label={`${t('label_budget_register_expense')}: ${concept.item.name}`}
                  >
                    <Iconify icon="solar:bill-list-bold" />
                  </IconButton>
                </Tooltip>
              )}
            </Stack>
          ))}
          {row.loose.amount > 0 && (
            <Stack direction="row" spacing={1} sx={{ py: 1.25 }}>
              <Typography variant="body2" sx={{ flexGrow: 1, color: 'text.secondary' }}>
                {t('label_budget_loose', { count: row.loose.count })}
              </Typography>
              <Typography variant="subtitle2">{fCurrency(row.loose.amount)}</Typography>
            </Stack>
          )}
        </Stack>
        <Button
          size="small"
          component={RouterLink}
          href={detailLink(side, row.category)}
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" />}
          sx={{ mt: 1 }}
        >
          {t(isExpense ? 'label_budget_view_expenses' : 'label_view_detail')}
        </Button>
      </BudgetCategoryCard>
    );
  };

  return (
    <Stack spacing={4}>
      <Box
        sx={{ gap: 3, display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' } }}
      >
        <StatCard
          icon="solar:round-arrow-down-bold-duotone"
          color="success.main"
          label={t('label_budget_received')}
          value={fCurrency(income.totals.actual)}
          progress={
            expectedIncome > 0 ? Math.min(100, (income.totals.actual / expectedIncome) * 100) : 0
          }
          caption={t('label_budget_of_expected', { amount: fCurrency(expectedIncome) })}
        />
        <StatCard
          icon="solar:round-arrow-up-bold-duotone"
          color="error.main"
          label={t('label_budget_spent')}
          value={fCurrency(expense.totals.actual)}
          progress={expense.totals.progress}
          over={expense.totals.over}
          caption={t(expense.totals.over ? 'label_budget_over_of' : 'label_budget_left_of', {
            amount: fCurrency(Math.abs(expense.totals.remaining)),
            planned: fCurrency(expense.totals.planned),
          })}
        />
        <StatCard
          icon="solar:scale-bold-duotone"
          color="info.main"
          label={t('label_budget_result')}
          value={fCurrency(real)}
          valueColor={real < 0 ? 'error.main' : 'success.main'}
          caption={t('label_budget_result_expected', { amount: fCurrency(expected) })}
        />
      </Box>

      {(over.length > 0 || unplanned.length > 0) && (
        <Alert
          severity="warning"
          action={
            <Button color="inherit" size="small" onClick={onPlan} sx={{ whiteSpace: 'nowrap' }}>
              {t('label_budget_adjust_plan')}
            </Button>
          }
        >
          {over.length > 0 && (
            <div>
              {t('label_budget_alert_over', {
                names: over.map((row) => categoryLabel(t, row.category)).join(', '),
              })}
            </div>
          )}
          {unplanned.length > 0 && (
            <div>
              {t('label_budget_alert_unplanned', {
                names: unplanned.map((row) => categoryLabel(t, row.category)).join(', '),
              })}
            </div>
          )}
        </Alert>
      )}

      {[
        ['expense', expense],
        ['income', income],
      ].map(([side, tracked]) => (
        <Box key={side} component="section">
          <Typography variant="h6" sx={{ mb: 1.5 }}>
            {t(side === 'expense' ? 'label_budget_out' : 'label_budget_in')}
          </Typography>
          {tracked.categories.length ? (
            <Stack spacing={1.5}>
              {tracked.categories.map((row) => renderCategory(side, row))}
            </Stack>
          ) : (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('label_budget_nothing_yet')}
            </Typography>
          )}
        </Box>
      ))}
    </Stack>
  );
}
