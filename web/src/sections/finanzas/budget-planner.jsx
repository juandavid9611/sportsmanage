import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';

import { Iconify } from 'src/components/iconify';

import { INCOME_CATEGORIES } from './income-logic';
import { BudgetAddConcept } from './budget-add-concept';
import { BudgetPlannerRow } from './budget-planner-row';
import { BudgetCategoryCard } from './budget-category-card';
import { BLOCK_COLORS, categoryLabel } from './budget-labels';
import { BLOCKS, isIncome, lineAmount, PLAYER_CHARGES } from './budget-logic';

// ----------------------------------------------------------------------
// Ajustar el plan: ingresos primero y luego los egresos por bloque. Cada categoría se abre para ver sus conceptos;
// las que no se usan quedan como botones para agregarlas.

const SECTIONS = [
  { id: 'income', kind: 'income', categories: [PLAYER_CHARGES, ...INCOME_CATEGORIES] },
  ...BLOCKS.map((block) => ({ ...block, kind: 'expense' })),
];

export function BudgetPlanner({
  items,
  plan,
  totals,
  averages,
  lastPrices,
  tournaments,
  chargesOffer,
  clubCategoryOf,
  onChangeLine,
  onAdd,
  onEdit,
  onArchive,
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState({});
  const [started, setStarted] = useState({}); // categorías vacías que se eligió abrir

  const keyOf = (kind, category) => `${kind}|${category}`;

  const byCategory = useMemo(() => {
    const map = new Map();
    items.forEach((item) => {
      const key = keyOf(isIncome(item) ? 'income' : 'expense', item.category);
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(item);
    });
    return map;
  }, [items]);

  const optionsOf = (kind, category) => {
    const saved = (byCategory.get(keyOf(kind, category)) || [])
      .filter((item) => !plan[item.id])
      .map((item) => ({
        name: item.name,
        // El del mes anterior; el del catálogo es el de cuando se creó el concepto.
        unit_cost: lastPrices?.[item.id] ?? item.unit_cost,
        hint: item.is_active ? '' : t('label_budget_item_inactive'),
      }));
    if (kind === 'income' || category !== 'Torneos') return saved;
    // Un torneo planeado en Finanzas > Torneos entra con lo que le falta por gastar.
    const planned = (byCategory.get(keyOf(kind, category)) || []).map((item) => item.name);
    return [
      ...saved,
      ...tournaments
        .filter((row) => row.status !== 'cerrado' && !planned.includes(row.name))
        .map((row) => ({
          name: row.name,
          unit_cost: Math.max(0, (row.totals?.costs || 0) - (row.totals?.spent || 0)),
          hint: t('label_budget_tournament_left'),
        }))
        .filter((row) => row.unit_cost > 0),
    ];
  };

  const renderCategory = (section, category) => {
    const key = keyOf(section.kind, category);
    const concepts = (byCategory.get(key) || [])
      .filter((item) => plan[item.id])
      .sort((a, b) => a.name.localeCompare(b.name, 'es'));
    const total = concepts.reduce((sum, item) => sum + lineAmount(plan[item.id]), 0);
    const average = section.kind === 'income' ? 0 : averages.byCategory[category] || 0;

    return (
      <BudgetCategoryCard
        key={key}
        category={category}
        title={categoryLabel(t, category)}
        color={section.kind === 'income' ? 'success.main' : BLOCK_COLORS[section.id]}
        caption={concepts.map((item) => item.name).join(', ') || t('label_budget_no_concepts')}
        value={
          <>
            <Typography variant="subtitle1">{fCurrency(total)}</Typography>
            {average > 0 && (
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('label_budget_average', {
                  amount: fCurrency(average, { maximumFractionDigits: 0 }),
                })}
              </Typography>
            )}
          </>
        }
        open={!!open[key]}
        onToggle={() => setOpen((prev) => ({ ...prev, [key]: !prev[key] }))}
      >
        <Divider sx={{ borderStyle: 'dashed' }} />
        <Stack divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
          {concepts.map((item) => (
            <BudgetPlannerRow
              key={item.id}
              item={item}
              line={plan[item.id]}
              average={averages.byItem[item.id]}
              clubCategory={clubCategoryOf(item)}
              onChange={(line) => onChangeLine(item.id, line)}
              onEdit={() => onEdit(item)}
              onArchive={() => onArchive(item)}
            />
          ))}
        </Stack>
        {concepts.length > 0 && <Divider sx={{ borderStyle: 'dashed' }} />}
        <BudgetAddConcept
          autoFocus={!concepts.length}
          options={optionsOf(section.kind, category)}
          onAdd={(concept) => onAdd({ ...concept, kind: section.kind, category })}
        />
      </BudgetCategoryCard>
    );
  };

  return (
    <Stack spacing={4}>
      {SECTIONS.map((section) => {
        const used = section.categories.filter((category) => {
          const key = keyOf(section.kind, category);
          return started[key] || (byCategory.get(key) || []).some((item) => plan[item.id]);
        });
        const unused = section.categories.filter((category) => !used.includes(category));
        const income = section.kind === 'income';
        return (
          <Box key={section.id} component="section">
            <Stack direction="row" alignItems="flex-end" spacing={2} sx={{ mb: 1.5 }}>
              <Box sx={{ flexGrow: 1 }}>
                <Typography variant="h6">{t(`label_budget_block_${section.id}`)}</Typography>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t(`label_budget_block_${section.id}_hint`)}
                </Typography>
              </Box>
              <Typography variant="h6">
                {fCurrency(income ? totals.plannedIncome : totals.blocks[section.id])}
              </Typography>
            </Stack>

            {income && chargesOffer && (
              <Alert
                severity="info"
                sx={{ mb: 1.5 }}
                action={
                  <Button color="inherit" size="small" onClick={chargesOffer.onUse}>
                    {t('label_budget_use')}
                  </Button>
                }
              >
                {t('label_budget_charges_offer', {
                  count: chargesOffer.count,
                  amount: fCurrency(chargesOffer.amount),
                })}
              </Alert>
            )}

            <Stack spacing={1.5}>{used.map((category) => renderCategory(section, category))}</Stack>

            {unused.length > 0 && (
              <Stack direction="row" sx={{ mt: used.length ? 1.5 : 0, gap: 1, flexWrap: 'wrap' }}>
                {unused.map((category) => (
                  <Chip
                    key={category}
                    variant="outlined"
                    label={categoryLabel(t, category)}
                    icon={<Iconify icon="mingcute:add-line" width={16} />}
                    onClick={() => {
                      const key = keyOf(section.kind, category);
                      setStarted((prev) => ({ ...prev, [key]: true }));
                      setOpen((prev) => ({ ...prev, [key]: true }));
                    }}
                    sx={{ borderStyle: 'dashed' }}
                  />
                ))}
              </Stack>
            )}
          </Box>
        );
      })}
    </Stack>
  );
}
