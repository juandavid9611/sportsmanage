import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { uuidv4 } from 'src/utils/uuidv4';
import { addDays, countDays } from 'src/utils/training-week';
import {
  moveCut,
  canSplit,
  isLocked,
  splitBlock,
  removeBlock,
  PERIOD_DAYS,
  proposeSeason,
  MESOCYCLE_DAYS,
} from 'src/utils/training-season';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';

import { DayField } from './day-field';
import { SeasonTimeline } from './season-timeline';
import { PERIOD_TYPES, MESOCYCLE_TYPES } from './season-options';

// ----------------------------------------------------------------------

// Step 3: the season divided in periods and mesocycles.
export function SeasonBlocks({ form, matches, matchesLoading, onChange }) {
  const { t } = useTranslation();
  const [replacing, setReplacing] = useState(false);
  const locked = form.mesocycles.some(isLocked);

  const propose = () => {
    onChange(
      proposeSeason({
        startDate: form.startDate,
        endDate: form.endDate,
        matches,
        newId: uuidv4,
        nameOf: (type, number) => `${t(`season_mesocycle_${type}`)} ${number}`,
      })
    );
    setReplacing(false);
  };

  if (!form.mesocycles.length)
    return (
      <EmptyContent
        filled
        title={t('season_divide_title')}
        description={t('season_divide_hint', { count: matches.length })}
        action={
          <Button variant="contained" disabled={matchesLoading} onClick={propose} sx={{ mt: 3 }}>
            {t('season_propose')}
          </Button>
        }
        sx={{ py: 8 }}
      />
    );

  const list = (name, blocks, types, prefix, limits) => (
    <Stack spacing={1.5}>
      {blocks.map((block, index) => {
        const fixed = isLocked(block);
        const previous = blocks[index - 1];
        const patch = (changes) =>
          onChange({
            [name]: blocks.map((item) => (item === block ? { ...item, ...changes } : item)),
          });
        return (
          <Box
            key={block.id}
            sx={{
              p: 1.5,
              gap: 1.5,
              display: 'grid',
              borderRadius: 1.5,
              alignItems: 'center',
              bgcolor: (theme) => theme.palette.background.neutral,
              gridTemplateColumns: {
                xs: '1fr',
                md: name === 'mesocycles' ? '2fr 1.3fr 160px 100px auto' : '1.3fr 160px 100px auto',
              },
            }}
          >
            {name === 'mesocycles' && (
              <TextField
                size="small"
                disabled={fixed}
                label={t('season_block_name')}
                value={block.name}
                onChange={(event) => patch({ name: event.target.value })}
                inputProps={{ maxLength: 120 }}
              />
            )}
            <TextField
              select
              size="small"
              disabled={fixed}
              label={t('season_block_type')}
              value={block.type}
              onChange={(event) => patch({ type: event.target.value })}
            >
              {types.map((type) => (
                <MenuItem key={type} value={type}>
                  {t(`${prefix}_${type}`)}
                </MenuItem>
              ))}
            </TextField>
            <DayField
              label={t('training_week_from')}
              value={block.startDate}
              // The first one starts with the season.
              disabled={!previous || fixed || isLocked(previous)}
              min={previous && addDays(previous.startDate, limits.min)}
              max={addDays(block.endDate, 1 - limits.min)}
              onChange={(day) => onChange({ [name]: moveCut(blocks, index - 1, day, limits) })}
            />
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('season_week_count', {
                count: Math.round(countDays(block.startDate, block.endDate) / 7) || 1,
              })}
            </Typography>
            <Stack direction="row" justifyContent="flex-end">
              {fixed && (
                <Tooltip title={t('season_block_locked')}>
                  <Box sx={{ p: 1, color: 'text.disabled' }}>
                    <Iconify icon="solar:lock-bold" />
                  </Box>
                </Tooltip>
              )}
              {!fixed && (
                <>
                  <Tooltip title={t('season_split')}>
                    <span>
                      <IconButton
                        aria-label={t('season_split')}
                        disabled={!canSplit(block)}
                        onClick={() =>
                          onChange({
                            [name]: splitBlock(blocks, block.id, {
                              id: uuidv4(),
                              ...(block.name !== undefined && {
                                name: t('season_split_name', { name: block.name }).slice(0, 120),
                              }),
                            }),
                          })
                        }
                      >
                        <Iconify icon="mdi:call-split" />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title={t('season_join')}>
                    <span>
                      <IconButton
                        color="error"
                        aria-label={t('season_join')}
                        disabled={blocks.length < 2}
                        onClick={() => onChange({ [name]: removeBlock(blocks, block.id, limits) })}
                      >
                        <Iconify icon="solar:trash-bin-trash-bold" />
                      </IconButton>
                    </span>
                  </Tooltip>
                </>
              )}
            </Stack>
          </Box>
        );
      })}
    </Stack>
  );

  return (
    <Stack spacing={3}>
      <Alert severity="info">{t('season_blocks_hint')}</Alert>
      <Card variant="outlined" sx={{ p: 2 }}>
        <SeasonTimeline
          plan={form}
          matches={matches}
          onChange={onChange}
          showLoads={form.stage !== 'initiation'}
        />
      </Card>

      <Typography variant="subtitle1">{t('season_mesocycles')}</Typography>
      {list('mesocycles', form.mesocycles, MESOCYCLE_TYPES, 'season_mesocycle', MESOCYCLE_DAYS)}
      <Typography variant="subtitle1">{t('season_periods')}</Typography>
      {list('periods', form.periods, PERIOD_TYPES, 'season_period', PERIOD_DAYS)}

      {!locked && (
        <Button
          variant="soft"
          color="inherit"
          startIcon={<Iconify icon="solar:restart-bold" />}
          onClick={() => setReplacing(true)}
          sx={{ alignSelf: 'flex-start' }}
        >
          {t('season_propose_again')}
        </Button>
      )}
      <ConfirmDialog
        open={replacing}
        onClose={() => setReplacing(false)}
        title={t('season_propose_again')}
        content={t('season_propose_again_confirm')}
        action={
          <Button variant="contained" onClick={propose}>
            {t('season_replace')}
          </Button>
        }
      />
    </Stack>
  );
}
