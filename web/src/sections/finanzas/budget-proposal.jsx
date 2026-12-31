import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Divider from '@mui/material/Divider';
import Checkbox from '@mui/material/Checkbox';
import ButtonBase from '@mui/material/ButtonBase';
import Typography from '@mui/material/Typography';
import FormControlLabel from '@mui/material/FormControlLabel';

import { fCurrency } from 'src/utils/format-number';

import { varAlpha } from 'src/theme/styles';

import { Iconify } from 'src/components/iconify';

import { categoryLabel } from './budget-labels';
import { blockOf, lineAmount, CLUB_BLOCKS } from './budget-logic';

// ----------------------------------------------------------------------
// "¿De dónde partimos?": se elige una base, se ajusta y se quita lo que no aplica. No guarda nada.

const ADJUSTMENTS = [0, 0.05, 0.1, -0.1];

export function BudgetProposal({
  sources,
  source,
  onSource,
  percent,
  onPercent,
  lines,
  isSelected,
  onToggle,
  replaces,
}) {
  const { t } = useTranslation();

  const groups = [
    { id: 'income', lines: lines.filter((line) => line.kind === 'income') },
    ...CLUB_BLOCKS.map((block) => ({
      id: block.id,
      lines: lines.filter(
        (line) => line.kind !== 'income' && line.recurring && blockOf(line.category) === block.id
      ),
    })),
    {
      id: 'once',
      lines: lines.filter((line) => line.kind !== 'income' && !line.recurring),
    },
  ].filter((group) => group.lines.length);

  return (
    <Stack spacing={3}>
      <Card sx={{ p: 3 }}>
        <Typography variant="h5">{t('label_budget_start_title')}</Typography>
        <Typography variant="body2" sx={{ mt: 0.5, mb: 2.5, color: 'text.secondary' }}>
          {t(replaces ? 'label_budget_start_replace' : 'label_budget_start_hint')}
        </Typography>

        <Box sx={{ gap: 1.5, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
          {sources.map((option) => {
            const active = option.id === source;
            return (
              <ButtonBase
                key={option.id}
                aria-pressed={active}
                onClick={() => onSource(option.id)}
                sx={{
                  p: 2,
                  gap: 1.5,
                  textAlign: 'left',
                  borderRadius: 1.5,
                  justifyContent: 'flex-start',
                  border: (theme) =>
                    `solid 1px ${active ? theme.vars.palette.primary.main : theme.vars.palette.divider}`,
                  bgcolor: (theme) =>
                    active ? varAlpha(theme.vars.palette.primary.mainChannel, 0.08) : 'transparent',
                }}
              >
                <Iconify
                  width={28}
                  icon={option.icon}
                  sx={{ flexShrink: 0, color: active ? 'primary.main' : 'text.secondary' }}
                />
                <Box>
                  <Typography variant="subtitle2">{option.title}</Typography>
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {option.description}
                  </Typography>
                </Box>
              </ButtonBase>
            );
          })}
        </Box>

        <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>
          {t('label_budget_adjust')}
        </Typography>
        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
          {ADJUSTMENTS.map((value) => (
            <Chip
              key={value}
              onClick={() => onPercent(value)}
              color={percent === value ? 'primary' : 'default'}
              variant={percent === value ? 'filled' : 'outlined'}
              label={
                value
                  ? `${value > 0 ? '+' : '−'}${Math.abs(value * 100)} %`
                  : t('label_budget_adjust_none')
              }
            />
          ))}
        </Stack>
      </Card>

      {groups.map((group) => (
        <Card key={group.id} sx={{ p: 3 }}>
          <Typography variant="subtitle1">{t(`label_budget_block_${group.id}`)}</Typography>
          <Typography variant="body2" sx={{ mb: 1, color: 'text.secondary' }}>
            {t(`label_budget_block_${group.id}_hint`)}
          </Typography>
          <Stack divider={<Divider sx={{ borderStyle: 'dashed' }} />}>
            {group.lines.map((line) => {
              const selected = isSelected(line);
              return (
                <Stack key={line.key} direction="row" alignItems="center" spacing={1}>
                  <FormControlLabel
                    control={<Checkbox checked={selected} onChange={() => onToggle(line)} />}
                    label={
                      <>
                        <Typography variant="subtitle2" noWrap>
                          {line.name}
                        </Typography>
                        <Typography
                          variant="caption"
                          component="div"
                          noWrap
                          sx={{ color: 'text.secondary' }}
                        >
                          {categoryLabel(t, line.category)}
                          {line.quantity > 1 &&
                            ` · ${line.quantity} × ${fCurrency(line.unit_cost)}`}
                        </Typography>
                      </>
                    }
                    sx={{
                      py: 0.5,
                      flexGrow: 1,
                      minWidth: 0,
                      '& .MuiFormControlLabel-label': { minWidth: 0 },
                    }}
                  />
                  <Typography
                    variant="subtitle2"
                    sx={{ flexShrink: 0, color: selected ? 'text.primary' : 'text.disabled' }}
                  >
                    {fCurrency(lineAmount(line))}
                  </Typography>
                </Stack>
              );
            })}
          </Stack>
        </Card>
      ))}
    </Stack>
  );
}
