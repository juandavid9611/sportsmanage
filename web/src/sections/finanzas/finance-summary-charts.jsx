import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import { useTheme } from '@mui/material/styles';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';
import ButtonBase from '@mui/material/ButtonBase';

import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';

import { Chart, useChart } from 'src/components/chart';

import { accountLink } from './finance-summary-params';
import { formatKpi, formatMoney } from './finance-summary-kpis';
import {
  agingLink,
  funnelLink,
  AGING_LABELS,
  FUNNEL_LABELS,
  incomeItemLabel,
  incomeSliceLink,
  expenseSliceLink,
} from './finance-summary-charts-logic';

// ----------------------------------------------------------------------
// Gráficos del Resumen financiero (fase 2). Todo llega calculado en `summary.charts`; cada barra o segmento lleva a
// su lista con los filtros del resumen (cursor de mano y "Ver detalle").

const CLICKABLE = {
  '& .apexcharts-bar-area, & .apexcharts-pie-area, & .apexcharts-series path': {
    cursor: 'pointer',
  },
};

const monthLabel = (month) => {
  const [y, m] = month.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, 15)).toLocaleDateString('es-CO', {
    month: 'short',
    timeZone: 'UTC',
  });
};

const shortMoney = (value) => {
  const n = Number(value) || 0;
  if (Math.abs(n) >= 1e6)
    return `$${(n / 1e6).toLocaleString('es-CO', { maximumFractionDigits: 1 })} M`;
  if (Math.abs(n) >= 1e3) return `$${Math.round(n / 1e3).toLocaleString('es-CO')} mil`;
  return `$${n.toLocaleString('es-CO')}`;
};

function ChartCard({ title, subheader, children, action, sx }) {
  return (
    <Card sx={{ height: 1, display: 'flex', flexDirection: 'column', ...sx }}>
      <CardHeader title={title} subheader={subheader} action={action} />
      <Box sx={{ p: 2, pt: 1, flexGrow: 1 }}>{children}</Box>
    </Card>
  );
}

function EmptyChart() {
  const { t } = useTranslation();
  return (
    <Stack alignItems="center" justifyContent="center" sx={{ height: 1, minHeight: 200 }}>
      <Typography variant="body2" sx={{ color: 'text.secondary', textAlign: 'center' }}>
        {t('label_summary_chart_empty')}
      </Typography>
    </Stack>
  );
}

// ── 1. ingresos vs. egresos por mes + balance neto acumulado ───────────────
export function MonthlyIncomeExpenseChart({ monthly, onSelectMonth }) {
  const { t } = useTranslation();
  const theme = useTheme();

  const incomeName = t('label_total_income');
  const cumulativeName = t('label_summary_cumulative_net');
  const baseOptions = useChart({
    chart: {
      stacked: false,
      events: {
        // Clic en cualquier punto de un mes (barras o línea) -> el resumen pasa a ese mes.
        click: (_event, _ctx, { dataPointIndex }) => {
          if (dataPointIndex >= 0 && monthly[dataPointIndex]) {
            onSelectMonth(monthly[dataPointIndex].month);
          }
        },
      },
    },
    colors: [theme.palette.success.main, theme.palette.error.main, theme.palette.info.main],
    stroke: { width: [0, 0, 3] },
    plotOptions: { bar: { columnWidth: '55%', borderRadius: 3 } },
    xaxis: { categories: monthly.map((m) => monthLabel(m.month)) },
    tooltip: { shared: true, intersect: false, y: { formatter: (value) => formatMoney(value) } },
    legend: { show: true, position: 'top', horizontalAlign: 'right' },
  });
  // Barras (ingresos y egresos) en el eje izquierdo; el balance acumulado en su propio eje a la derecha, para que
  // su tamaño no aplaste las barras. Va después de useChart: este mezcla `yaxis` como un solo objeto.
  const options = {
    ...baseOptions,
    yaxis: [
      { seriesName: incomeName },
      { seriesName: incomeName, show: false },
      { seriesName: cumulativeName, opposite: true },
    ].map((axis) => ({
      ...baseOptions.yaxis,
      ...axis,
      labels: { ...baseOptions.yaxis?.labels, formatter: shortMoney },
    })),
  };

  const hasData = monthly.some((m) => m.income || m.expenses);
  return (
    <ChartCard
      title={t('label_summary_chart_monthly')}
      subheader={t('label_summary_chart_monthly_help')}
    >
      {hasData ? (
        <Box sx={CLICKABLE}>
          <Chart
            type="line"
            height={320}
            options={options}
            series={[
              { name: incomeName, type: 'column', data: monthly.map((m) => m.income) },
              {
                name: t('label_total_expense'),
                type: 'column',
                data: monthly.map((m) => m.expenses),
              },
              {
                name: cumulativeName,
                type: 'line',
                data: monthly.map((m) => m.cumulative_net),
              },
            ]}
          />
        </Box>
      ) : (
        <EmptyChart />
      )}
    </ChartCard>
  );
}

// ── 2. flujo de caja: saldo de las cuentas al final de cada mes ────────────
export function CashFlowChart({ monthly, bankAccountId }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const router = useRouter();

  const options = useChart({
    chart: { events: { click: () => router.push(accountLink(bankAccountId)) } },
    colors: [theme.palette.primary.main],
    stroke: { width: 3 },
    fill: { type: 'gradient', gradient: { opacityFrom: 0.4, opacityTo: 0 } },
    xaxis: { categories: monthly.map((m) => monthLabel(m.month)) },
    yaxis: { labels: { formatter: shortMoney } },
    tooltip: { y: { formatter: (value) => formatMoney(value) } },
  });

  const hasData = monthly.some((m) => m.cash);
  return (
    <ChartCard title={t('label_summary_chart_cash')} subheader={t('label_summary_chart_cash_help')}>
      {hasData ? (
        <Tooltip title={t('label_view_detail')} followCursor>
          <Box sx={{ cursor: 'pointer' }}>
            <Chart
              type="area"
              height={320}
              options={options}
              series={[{ name: t('label_kpi_cash_balance'), data: monthly.map((m) => m.cash) }]}
            />
          </Box>
        </Tooltip>
      ) : (
        <EmptyChart />
      )}
    </ChartCard>
  );
}

// ── 3. composición de ingresos (dona) + aviso de concentración ─────────────
export function IncomeCompositionChart({ composition, filters }) {
  const { t } = useTranslation();
  const router = useRouter();
  const items = composition?.items || [];
  const labels = items.map((item) => incomeItemLabel(item, t));

  const options = useChart({
    chart: {
      events: {
        dataPointSelection: (_event, _ctx, { dataPointIndex }) => {
          if (items[dataPointIndex]) router.push(incomeSliceLink(items[dataPointIndex], filters));
        },
      },
    },
    labels,
    legend: { show: true, position: 'bottom' },
    tooltip: { y: { formatter: (value) => formatMoney(value) } },
    plotOptions: {
      pie: {
        donut: {
          labels: {
            show: true,
            value: { formatter: (value) => shortMoney(value) },
            total: {
              label: t('label_total_income'),
              formatter: () => shortMoney(composition.total),
            },
          },
        },
      },
    },
  });

  const top = composition?.concentration;
  const topItem = top && items.find((i) => i.source === top.source && i.key === top.key);
  return (
    <ChartCard title={t('label_summary_chart_income_mix')}>
      {top && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {t('label_summary_concentration', {
            share: formatKpi(top.share, 'pct'),
            source: topItem ? incomeItemLabel(topItem, t) : top.key,
          })}
        </Alert>
      )}
      {items.length ? (
        <Box sx={CLICKABLE}>
          <Chart
            type="donut"
            height={320}
            options={options}
            series={items.map((i) => Number(i.amount))}
          />
        </Box>
      ) : (
        <EmptyChart />
      )}
    </ChartCard>
  );
}

// ── 4. composición de egresos por categoría + % gasto deportivo ────────────
export function ExpenseCompositionChart({ composition, filters }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const router = useRouter();
  const items = composition?.items || [];

  const options = useChart({
    chart: {
      events: {
        dataPointSelection: (_event, _ctx, { dataPointIndex }) => {
          if (items[dataPointIndex]) router.push(expenseSliceLink(items[dataPointIndex], filters));
        },
      },
    },
    colors: [theme.palette.error.main],
    plotOptions: { bar: { horizontal: true, barHeight: '60%', borderRadius: 3 } },
    xaxis: { categories: items.map((i) => i.key), labels: { formatter: shortMoney } },
    tooltip: { y: { formatter: (value) => formatMoney(value) } },
    dataLabels: { enabled: false },
  });

  const share = composition?.sporting_share_of_income;
  return (
    <ChartCard
      title={t('label_summary_chart_expense_mix')}
      action={
        <Tooltip
          title={t('label_summary_sporting_help', {
            categories: (composition?.sporting_categories || []).join(', '),
          })}
        >
          <Box sx={{ textAlign: 'right', pr: 1 }}>
            <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }}>
              {t('label_summary_sporting_share')}
            </Typography>
            <Typography variant="subtitle1">{formatKpi(share, 'pct')}</Typography>
          </Box>
        </Tooltip>
      }
    >
      {items.length ? (
        <Box sx={CLICKABLE}>
          <Chart
            type="bar"
            height={Math.max(220, items.length * 44)}
            options={options}
            series={[{ name: t('label_total_expense'), data: items.map((i) => Number(i.amount)) }]}
          />
        </Box>
      ) : (
        <EmptyChart />
      )}
    </ChartCard>
  );
}

// ── 5. antigüedad de cartera ───────────────────────────────────────────────
export function ReceivablesAgingChart({ aging, filters }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const router = useRouter();
  const buckets = aging || [];

  const options = useChart({
    chart: {
      events: {
        dataPointSelection: (_event, _ctx, { dataPointIndex }) => {
          if (buckets[dataPointIndex]) router.push(agingLink(buckets[dataPointIndex], filters));
        },
      },
    },
    colors: [
      theme.palette.success.main,
      theme.palette.warning.light,
      theme.palette.warning.main,
      theme.palette.error.light,
      theme.palette.error.main,
    ],
    plotOptions: { bar: { distributed: true, columnWidth: '55%', borderRadius: 3 } },
    legend: { show: false },
    xaxis: { categories: buckets.map((b) => t(AGING_LABELS[b.key])) },
    yaxis: { labels: { formatter: shortMoney } },
    tooltip: {
      y: {
        formatter: (value, { dataPointIndex }) =>
          `${formatMoney(value)} · ${t('label_summary_charges_count', {
            count: buckets[dataPointIndex]?.charges || 0,
          })}`,
      },
    },
  });

  const hasData = buckets.some((b) => b.amount);
  return (
    <ChartCard
      title={t('label_summary_chart_aging')}
      subheader={t('label_summary_chart_aging_help')}
    >
      {hasData ? (
        <Box sx={CLICKABLE}>
          <Chart
            type="bar"
            height={300}
            options={options}
            series={[
              { name: t('label_kpi_receivables'), data: buckets.map((b) => Number(b.amount)) },
            ]}
          />
        </Box>
      ) : (
        <EmptyChart />
      )}
    </ChartCard>
  );
}

// ── 6. embudo de egresos: registrados -> aprobados -> pagados / rechazados ─
const FUNNEL_COLORS = {
  registered: 'info',
  approved: 'primary',
  paid: 'success',
  rejected: 'error',
};

export function ExpenseFunnel({ funnel, filters, period, note }) {
  const { t } = useTranslation();
  const stages = funnel || [];
  const base = Number(stages[0]?.amount) || 0;

  return (
    <ChartCard
      title={t('label_summary_chart_funnel')}
      subheader={[period ? `${fDate(period.from)} – ${fDate(period.to)}` : null, note]
        .filter(Boolean)
        .join(' · ')}
    >
      <Stack spacing={1.5}>
        {stages.map((stage) => {
          const width = base ? Math.max(8, (Number(stage.amount) / base) * 100) : 8;
          const color = FUNNEL_COLORS[stage.key];
          return (
            <Tooltip key={stage.key} title={t('label_view_detail')} placement="top" arrow>
              <ButtonBase
                component={RouterLink}
                href={funnelLink(stage, filters)}
                sx={{
                  display: 'block',
                  textAlign: 'left',
                  borderRadius: 1,
                  p: 1,
                  '&:hover': { bgcolor: 'action.hover' },
                }}
              >
                <Stack direction="row" justifyContent="space-between" sx={{ mb: 0.75 }}>
                  <Typography variant="subtitle2">{t(FUNNEL_LABELS[stage.key])}</Typography>
                  <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                    {t('label_summary_expenses_count', { count: stage.count })} ·{' '}
                    <Box component="span" sx={{ color: 'text.primary', fontWeight: 600 }}>
                      {formatMoney(stage.amount)}
                    </Box>
                  </Typography>
                </Stack>
                <Box
                  sx={{
                    height: 10,
                    borderRadius: 1,
                    bgcolor: (theme) => theme.palette.background.neutral,
                    overflow: 'hidden',
                  }}
                >
                  <Box
                    sx={{
                      height: 1,
                      width: `${width}%`,
                      bgcolor: `${color}.main`,
                      borderRadius: 1,
                    }}
                  />
                </Box>
              </ButtonBase>
            </Tooltip>
          );
        })}
      </Stack>
    </ChartCard>
  );
}
