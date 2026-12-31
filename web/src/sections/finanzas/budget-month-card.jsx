import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { useGetExpenses } from 'src/actions/expenses';
import { useGetBudgetItems, useGetBudgetQuantities } from 'src/actions/budgets';

import { filterByCategory } from './club-finance';
import { clubOnly, trackPlan, rowsToPlan, expenseMovements } from './budget-logic';

// ----------------------------------------------------------------------
// El presupuesto de un mes dentro del Resumen financiero: cuánto va gastado y el paso a verlo o hacerlo.

export function BudgetMonthCard({ month, categoryId, sx }) {
  const { t } = useTranslation();
  const { budgetItems, budgetItemsLoading, budgetItemsError } = useGetBudgetItems();
  const { budgetQuantities, budgetQuantitiesLoading, budgetQuantitiesError } =
    useGetBudgetQuantities(month);
  const { expenses, expensesLoading, expensesError } = useGetExpenses(true, month);
  if (budgetItemsError || budgetQuantitiesError || expensesError) {
    return (
      <Alert severity="warning" sx={sx}>
        {t('label_budget_card_error')}
      </Alert>
    );
  }
  if (budgetItemsLoading || budgetQuantitiesLoading || expensesLoading) return null;

  const items = clubOnly(filterByCategory(budgetItems, categoryId));
  const { totals } = trackPlan({
    items,
    plan: rowsToPlan(budgetQuantities, items),
    movements: expenseMovements(clubOnly(filterByCategory(expenses, categoryId))),
  });
  const planned = totals.planned > 0;
  const name = dayjs(`${month}-01`).format('MMMM');

  return (
    <Card sx={{ p: 2.5, ...sx }}>
      <Stack
        spacing={2}
        direction={{ xs: 'column', sm: 'row' }}
        alignItems={{ sm: 'center' }}
        justifyContent="space-between"
      >
        <Box sx={{ flexGrow: 1 }}>
          <Typography variant="subtitle1">{t('label_budget_plan_of', { month: name })}</Typography>
          <Typography
            variant="body2"
            sx={{ color: totals.over && planned ? 'error.main' : 'text.secondary' }}
          >
            {planned
              ? t('label_budget_card_progress', {
                  spent: fCurrency(totals.actual),
                  planned: fCurrency(totals.planned),
                })
              : t('label_budget_track_empty', { month: name })}
          </Typography>
          {planned && (
            <LinearProgress
              variant="determinate"
              value={totals.progress}
              color={totals.over ? 'error' : 'primary'}
              sx={{ mt: 1.5, height: 6, borderRadius: 1 }}
            />
          )}
        </Box>
        <Button
          variant="soft"
          component={RouterLink}
          href={`${paths.dashboard.finanzas.budget}?mes=${month}&vista=${planned ? 'seguimiento' : 'planear'}`}
          sx={{ flexShrink: 0 }}
        >
          {t(planned ? 'label_budget_view' : 'label_budget_create')}
        </Button>
      </Stack>
    </Card>
  );
}
