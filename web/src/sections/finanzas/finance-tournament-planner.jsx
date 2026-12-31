import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { fCurrency } from 'src/utils/format-number';

import { useGetFinanceTournaments } from 'src/actions/finance-tournaments';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { BudgetPlanner } from './budget-planner';
import { PlanRow, RowHint } from './budget-planner-row';
import { nameKey, PLAYER_CHARGES, TOURNAMENT_BLOCKS } from './budget-logic';
import {
  copyLines,
  upsertLine,
  isLocalLineId,
  newLocalLineId,
  costSuggestions,
  togglePerPlayer,
  PLAYERS_ITEM_ID,
  priceToBreakEven,
  MAX_TOURNAMENT_LINES,
  tournamentExpenseHref,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// "Planear" de un torneo: jugadores × precio y sus costos por categoría, con las piezas del presupuesto del club.

const SECTIONS = [
  { id: 'income', kind: 'income', categories: [PLAYER_CHARGES], fixed: true },
  ...TOURNAMENT_BLOCKS.map((block) => ({ ...block, kind: 'expense' })),
];
const OPEN = { [`income|${PLAYER_CHARGES}`]: true };

export function FinanceTournamentPlanner({
  tournamentId,
  draft,
  budget,
  totals,
  onChange,
  onEditLine,
  onRemoveLine,
}) {
  const { t } = useTranslation();
  const { financeTournaments } = useGetFinanceTournaments();
  const { items, plan } = budget;
  const safePrice = priceToBreakEven(draft);

  const saveLine = (line) => onChange((prev) => ({ lines: upsertLine(prev.lines, line) }));

  const suggestionsOf = (kind, category) =>
    kind === 'income' ? [] : costSuggestions(financeTournaments, draft, tournamentId, category);

  const handleAdd = async ({ category, name, unit_cost }) => {
    if (draft.lines.length >= MAX_TOURNAMENT_LINES) {
      toast.error(t('label_finance_tournament_err_max_lines', { max: MAX_TOURNAMENT_LINES }));
      return false;
    }
    const known = suggestionsOf('expense', category).find(
      (row) => nameKey(row.name) === nameKey(name) && row.unit_cost === unit_cost
    );
    saveLine({
      id: newLocalLineId(),
      name,
      category,
      amount: unit_cost,
      per_player: !!known?.per_player,
      notes: '',
    });
    return true;
  };

  const renderPlayers = (item) => (
    <PlanRow
      allowZero
      name={item.name}
      line={plan[item.id]}
      onChange={(line) =>
        onChange({
          expectedPlayers: Math.min(10000, line.quantity),
          pricePerPlayer: line.unit_cost,
        })
      }
      hint={
        draft.pricePerPlayer < safePrice && (
          <RowHint
            text={t('label_finance_tournament_break_even_at', {
              amount: fCurrency(safePrice),
            })}
            onUse={() => onChange({ pricePerPlayer: safePrice })}
          />
        )
      }
    />
  );

  const renderRow = (item) => {
    if (item.id === PLAYERS_ITEM_ID) return renderPlayers(item);
    const line = draft.lines.find((row) => row.id === item.id);
    return (
      <PlanRow
        name={line.name}
        line={plan[item.id]}
        hint={
          line.notes && (
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {line.notes}
            </Typography>
          )
        }
        onChange={(next) => saveLine({ ...line, amount: next.unit_cost })}
        quantityField={
          <TextField
            select
            size="small"
            value={line.per_player ? 'player' : 'fixed'}
            onChange={(event) =>
              saveLine(
                togglePerPlayer(line, event.target.value === 'player', draft.expectedPlayers)
              )
            }
            SelectProps={{
              SelectDisplayProps: { 'aria-label': `${t('label_budget_quantity')}: ${line.name}` },
            }}
            sx={{ width: 136, flexShrink: 0 }}
          >
            <MenuItem value="fixed">{t('label_finance_tournament_type_fixed')}</MenuItem>
            <MenuItem value="player">
              {t('label_finance_tournament_n_players', { count: draft.expectedPlayers })}
            </MenuItem>
          </TextField>
        }
        actions={[
          {
            icon: 'solar:pen-bold',
            label: t('label_finance_tournament_edit_cost'),
            onClick: () => onEditLine(line),
          },
          ...(isLocalLineId(line.id)
            ? []
            : [
                {
                  icon: 'solar:bill-list-bold',
                  label: t('label_finance_tournament_register_expense'),
                  href: tournamentExpenseHref(paths.dashboard.finanzas.new, tournamentId, line.id),
                },
              ]),
          {
            icon: 'solar:trash-bin-trash-bold',
            label: t('label_finance_tournament_remove_cost'),
            onClick: () => onRemoveLine(line),
            danger: true,
          },
        ]}
      />
    );
  };

  const sources = draft.lines.length
    ? []
    : financeTournaments.filter((row) => row.id !== tournamentId && row.lines?.length).slice(0, 4);

  return (
    <>
      {sources.length > 0 && (
        <Card sx={{ p: 3 }}>
          <Typography variant="h5">{t('label_budget_start_title')}</Typography>
          <Typography variant="body2" sx={{ mt: 0.5, mb: 2, color: 'text.secondary' }}>
            {t('label_finance_tournament_copy_hint')}
          </Typography>
          <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
            {sources.map((row) => (
              <Button
                key={row.id}
                variant="soft"
                startIcon={<Iconify icon="solar:copy-bold-duotone" />}
                onClick={() =>
                  onChange((prev) => ({
                    lines: copyLines(row.lines),
                    expectedPlayers: prev.expectedPlayers || row.expected_players,
                    pricePerPlayer: prev.pricePerPlayer || row.price_per_player,
                  }))
                }
              >
                {`${row.name} · ${fCurrency(row.totals?.costs || 0)}`}
              </Button>
            ))}
          </Stack>
        </Card>
      )}
      <BudgetPlanner
        sections={SECTIONS}
        items={items}
        plan={plan}
        totals={totals}
        initialOpen={OPEN}
        suggestionsOf={suggestionsOf}
        renderRow={renderRow}
        onAdd={handleAdd}
      />
    </>
  );
}
