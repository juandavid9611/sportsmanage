import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

import { fDate } from 'src/utils/format-time';
import { fNumber, fCurrency } from 'src/utils/format-number';

import { cardsToView } from './insight-cards';

// ----------------------------------------------------------------------
// The cards of one insights response, formatted with the app's locale (fNumber / fCurrency / fDate).

const FORMATTERS = {
  int: (value) => fNumber(value, { maximumFractionDigits: 0 }),
  ratio: (value) => fNumber(value, { maximumFractionDigits: 2 }),
  money: (value, currency) => fCurrency(value, { currency }),
  date: (value) => fDate(value),
};

export function useInsightCards(response) {
  const { t, i18n } = useTranslation();

  return useMemo(
    () => cardsToView(response, t, FORMATTERS),
    // The language changes the labels and the number format.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [response, t, i18n.resolvedLanguage]
  );
}
