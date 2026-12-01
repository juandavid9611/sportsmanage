import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Skeleton from '@mui/material/Skeleton';
import { useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';

import { RouterLink } from 'src/routes/components';

import { Iconify } from 'src/components/iconify';
import { Chart, useChart } from 'src/components/chart';

import { formatKpi, changeTone, formatChange } from './finance-summary-kpis';

// ----------------------------------------------------------------------
// Tarjeta de un KPI del Resumen financiero: valor, variación vs el periodo anterior (flecha verde/roja según si
// subir es bueno) y sparkline de 12 meses. Toda la tarjeta lleva al detalle ("Ver detalle").

export function FinanceSummaryKpiCard({ card, kpi, href, caption, valueColor, sx }) {
  const { t } = useTranslation();
  const theme = useTheme();

  const tone = changeTone(kpi?.change, kpi?.up_is_good);
  const changeText = formatChange(kpi?.change, kpi?.change_unit);
  const series = (kpi?.series || []).map((value) => (value === null ? 0 : Number(value)));
  const hasSeries = series.some((value) => value !== 0);
  const lineColor = tone === 'error' ? theme.palette.error.main : theme.palette.primary.main;

  const chartOptions = useChart({
    chart: { sparkline: { enabled: true } },
    colors: [lineColor],
    stroke: { width: 2 },
    tooltip: { enabled: false },
    grid: { padding: { top: 2, bottom: 2 } },
  });

  const content = (
    <Stack spacing={1} sx={{ p: 2.5, height: 1 }}>
      <Stack direction="row" alignItems="center" spacing={1}>
        <Iconify icon={card.icon} width={22} sx={{ color: 'text.secondary', flexShrink: 0 }} />
        <Typography variant="subtitle2" sx={{ color: 'text.secondary', flexGrow: 1 }} noWrap>
          {t(card.label)}
        </Typography>
      </Stack>

      <Typography
        variant="h5"
        sx={{ color: valueColor || 'text.primary', wordBreak: 'break-word' }}
      >
        {formatKpi(kpi?.value, card.format)}
      </Typography>

      <Stack direction="row" alignItems="flex-end" spacing={1} sx={{ minHeight: 36 }}>
        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          {changeText ? (
            <Stack
              direction="row"
              alignItems="center"
              spacing={0.5}
              sx={{
                typography: 'caption',
                fontWeight: 'fontWeightSemiBold',
                color: tone === 'default' ? 'text.disabled' : `${tone}.main`,
              }}
            >
              <Iconify
                width={16}
                icon={kpi.change >= 0 ? 'eva:trending-up-fill' : 'eva:trending-down-fill'}
              />
              <span>{changeText}</span>
            </Stack>
          ) : (
            <Typography variant="caption" sx={{ color: 'text.disabled' }}>
              {t('label_kpi_no_comparison')}
            </Typography>
          )}
          {caption && (
            <Typography variant="caption" component="div" sx={{ color: 'text.secondary' }} noWrap>
              {caption}
            </Typography>
          )}
        </Box>

        {hasSeries && (
          <Chart
            type="line"
            series={[{ data: series }]}
            options={chartOptions}
            width={72}
            height={32}
            sx={{ flexShrink: 0 }}
          />
        )}
      </Stack>
    </Stack>
  );

  if (!href) return <Card sx={{ height: 1, ...sx }}>{content}</Card>;

  return (
    <Tooltip title={t('label_view_detail')} placement="top" arrow>
      <Card sx={{ height: 1, ...sx }}>
        <CardActionArea component={RouterLink} href={href} sx={{ height: 1 }}>
          {content}
        </CardActionArea>
      </Card>
    </Tooltip>
  );
}

export function FinanceSummaryKpiCardSkeleton() {
  return (
    <Card sx={{ p: 2.5, height: 1 }}>
      <Skeleton width="60%" />
      <Skeleton variant="text" sx={{ typography: 'h4', my: 1 }} width="80%" />
      <Skeleton width="40%" />
    </Card>
  );
}
