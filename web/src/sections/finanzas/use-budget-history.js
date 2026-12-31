import { useMemo } from 'react';

import { getPaidAmount } from 'src/utils/payment-request';

import { useGetExpenses } from 'src/actions/expenses';
import { useGetClubPaymentRequests } from 'src/actions/paymentRequest';

import { filterByCategory } from './club-finance';
import { clubOnly, incomeMovements, expenseMovements } from './budget-logic';

// ----------------------------------------------------------------------
// Lo que de verdad pasó en los tres meses cerrados de `months` (sin torneos, que van aparte): la base de las
// propuestas y los promedios.

export function useBudgetHistory({ months, incomes, categoryId }) {
  const [first, second, third] = months;
  const expenses = [
    useGetExpenses(true, first),
    useGetExpenses(true, second),
    useGetExpenses(true, third),
  ];
  const charges = [
    useGetClubPaymentRequests(true, first),
    useGetClubPaymentRequests(true, second),
    useGetClubPaymentRequests(true, third),
  ];
  const expenseRows = expenses.map((month) => month.expenses);
  const chargeRows = charges.map((month) => month.paymentRequests);

  const history = useMemo(
    () => ({
      expenses: expenseRows.map((rows) =>
        expenseMovements(clubOnly(filterByCategory(rows, categoryId)))
      ),
      incomes: chargeRows.map((rows, index) =>
        incomeMovements({
          paymentRequests: clubOnly(filterByCategory(rows, categoryId, 'group')),
          incomes: filterByCategory(incomes, categoryId).filter((row) =>
            (row.date || '').startsWith(months[index])
          ),
          amountOf: getPaidAmount,
        })
      ),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [...expenseRows, ...chargeRows, incomes, categoryId, months]
  );

  return {
    history,
    historyLoading:
      expenses.some((month) => month.expensesLoading) ||
      charges.some((month) => month.paymentRequestsLoading),
    // Un mes que no cargó parecería un mes sin movimientos: con esto no se propone ni se promedia.
    historyError:
      expenses.some((month) => month.expensesError) ||
      charges.some((month) => month.paymentRequestsError),
  };
}
