import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';

import Chip from '@mui/material/Chip';

import { fDateRangeShortLabel } from 'src/utils/format-time';

import { chipProps, FiltersBlock, FiltersResult } from 'src/components/filters-result';

import { paymentTypeLabelKey } from './invoice-list-params';

// ----------------------------------------------------------------------

export function InvoiceTableFiltersResult({ filters, totalResults, onResetPage, sx }) {
  const { t } = useTranslation();
  const handleRemoveKeyword = useCallback(() => {
    onResetPage();
    filters.setState({ name: '' });
  }, [filters, onResetPage]);

  const handleRemoveService = useCallback(
    (inputValue) => {
      const newValue = filters.state.service.filter((item) => item !== inputValue);

      onResetPage();
      filters.setState({ service: newValue });
    },
    [filters, onResetPage]
  );

  const handleRemoveType = useCallback(
    (inputValue) => {
      onResetPage();
      filters.setState({
        category: (filters.state.category || []).filter((item) => item !== inputValue),
      });
    },
    [filters, onResetPage]
  );

  const handleRemoveStatus = useCallback(() => {
    onResetPage();
    filters.setState({ status: 'all' });
  }, [filters, onResetPage]);

  const handleRemoveDate = useCallback(() => {
    onResetPage();
    filters.setState({ startDate: null, endDate: null });
  }, [filters, onResetPage]);

  return (
    <FiltersResult totalResults={totalResults} onReset={filters.onResetState} sx={sx}>
      <FiltersBlock label={t('filter_label_service')} isShow={!!filters.state.service.length}>
        {filters.state.service.map((item) => (
          <Chip {...chipProps} key={item} label={item} onDelete={() => handleRemoveService(item)} />
        ))}
      </FiltersBlock>

      <FiltersBlock label={t('label_payment_type')} isShow={!!filters.state.category?.length}>
        {(filters.state.category || []).map((item) => (
          <Chip
            {...chipProps}
            key={item}
            label={paymentTypeLabelKey(item) ? t(paymentTypeLabelKey(item)) : item}
            onDelete={() => handleRemoveType(item)}
          />
        ))}
      </FiltersBlock>

      <FiltersBlock label={t('filter_label_status')} isShow={filters.state.status !== 'all'}>
        <Chip
          {...chipProps}
          label={t(filters.state.status)}
          onDelete={handleRemoveStatus}
          sx={{ textTransform: 'capitalize' }}
        />
      </FiltersBlock>

      <FiltersBlock
        label={t('filter_label_date')}
        isShow={Boolean(filters.state.startDate && filters.state.endDate)}
      >
        <Chip
          {...chipProps}
          label={fDateRangeShortLabel(filters.state.startDate, filters.state.endDate)}
          onDelete={handleRemoveDate}
        />
      </FiltersBlock>

      <FiltersBlock label={t('filter_label_keyword')} isShow={!!filters.state.name}>
        <Chip {...chipProps} label={filters.state.name} onDelete={handleRemoveKeyword} />
      </FiltersBlock>
    </FiltersResult>
  );
}
