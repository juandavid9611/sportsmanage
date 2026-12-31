import { useRef } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ButtonBase from '@mui/material/ButtonBase';

import { fDate, fDateRangeShortLabel } from 'src/utils/format-time';
import { addDays, mondayOf, localDay, countDays } from 'src/utils/training-week';
import {
  weeksOf,
  moveCut,
  monthsOf,
  isLocked,
  PERIOD_DAYS,
  MESOCYCLE_DAYS,
} from 'src/utils/training-season';

import { Iconify } from 'src/components/iconify';

import { LOAD_COLOR, STATUS_COLOR } from '../week/week-options';
import { noon, BLOCK_COLOR, mesocycleName } from './season-options';

// ----------------------------------------------------------------------

const WEEK_WIDTH = 26;
const LABEL_WIDTH = 92;
const LOAD_HEIGHT = { low: 8, medium: 16, high: 24 };

const rangeText = (block) => fDateRangeShortLabel(noon(block.startDate), noon(block.endDate), true);

// The season as rows over the same scale. `onChange({ periods } | { mesocycles })` makes the cuts draggable;
// `weeks`: the planned weeks, `onWeek(monday)` opens one.
export function SeasonTimeline({
  plan,
  matches = [],
  weeks,
  onChange,
  onMesocycle,
  onWeek,
  showLoads = true,
}) {
  const { t } = useTranslation();
  const scaleRef = useRef(null);
  const { name, startDate, endDate, periods, mesocycles } = plan;
  const days = countDays(startDate, endDate);
  const today = localDay(Date.now());

  const left = (day) => `${((countDays(startDate, day) - 1) / days) * 100}%`;
  const place = (block) => ({
    position: 'absolute',
    left: left(block.startDate),
    width: `${(countDays(block.startDate, block.endDate) / days) * 100}%`,
  });
  const dayAt = (clientX) => {
    const rect = scaleRef.current.getBoundingClientRect();
    return addDays(startDate, Math.round(((clientX - rect.left) / rect.width) * days));
  };

  const row = (label, height, children) => (
    <Box sx={{ display: 'flex', alignItems: 'center', minHeight: height }}>
      <Typography
        variant="caption"
        sx={{
          left: 0,
          zIndex: 3,
          flexShrink: 0,
          position: 'sticky',
          width: LABEL_WIDTH,
          color: 'text.secondary',
          bgcolor: 'background.paper',
        }}
      >
        {label}
      </Typography>
      <Box sx={{ position: 'relative', flexGrow: 1, height }}>{children}</Box>
    </Box>
  );

  // `color`: [text, background]; the one of its type if there is none.
  const bar = (block, text, onClick, color) => (
    <Tooltip key={block.id} title={`${text} · ${rangeText(block)}`}>
      <ButtonBase
        disableRipple={!onClick}
        onClick={onClick}
        tabIndex={onClick ? 0 : -1}
        sx={{
          ...place(block),
          top: 2,
          bottom: 2,
          px: '1px',
          cursor: onClick ? 'pointer' : 'default',
        }}
      >
        <Box
          sx={{
            px: 0.75,
            gap: 0.5,
            width: 1,
            height: 1,
            display: 'flex',
            borderRadius: 0.75,
            overflow: 'hidden',
            alignItems: 'center',
            color: color ? color[0] : `${BLOCK_COLOR[block.type]}.darker`,
            bgcolor: color ? color[1] : `${BLOCK_COLOR[block.type]}.light`,
          }}
        >
          {isLocked(block) && <Iconify icon="solar:lock-bold" width={12} sx={{ flexShrink: 0 }} />}
          <Typography variant="caption" noWrap sx={{ fontWeight: 'fontWeightSemiBold' }}>
            {text}
          </Typography>
        </Box>
      </ButtonBase>
    </Tooltip>
  );

  const cuts = (name, blocks, limits) =>
    onChange &&
    blocks.slice(0, -1).map((block, index) => {
      const next = blocks[index + 1];
      if (isLocked(block) || isLocked(next)) return null;
      const move = (day) => {
        const moved = moveCut(blocks, index, day, limits);
        if (moved !== blocks) onChange({ [name]: moved });
      };
      return (
        <Cut
          key={next.id}
          left={left(next.startDate)}
          label={t('season_move_cut', { date: fDate(noon(next.startDate), 'D MMM') })}
          // To the nearest Monday.
          onDrag={(clientX) => move(mondayOf(addDays(dayAt(clientX), 3)))}
          onStep={(amount) => move(addDays(mondayOf(next.startDate), amount * 7))}
        />
      );
    });

  const allWeeks = weeksOf(startDate, endDate);

  return (
    <Box sx={{ overflowX: 'auto', pb: 1 }}>
      <Box sx={{ minWidth: LABEL_WIDTH + allWeeks.length * WEEK_WIDTH, position: 'relative' }}>
        <Box
          ref={scaleRef}
          sx={{
            top: 0,
            right: 0,
            bottom: 0,
            left: LABEL_WIDTH,
            position: 'absolute',
            pointerEvents: 'none',
          }}
        >
          {today >= startDate && today <= endDate && (
            <Box
              title={t('season_today')}
              sx={{
                zIndex: 2,
                width: 2,
                height: 1,
                position: 'absolute',
                left: left(today),
                bgcolor: 'text.primary',
                opacity: 0.4,
              }}
            />
          )}
        </Box>

        {row(
          '',
          22,
          monthsOf(startDate, endDate).map((month) => (
            <Typography
              key={month.startDate}
              noWrap
              variant="caption"
              sx={{
                ...place(month),
                pl: 0.5,
                color: 'text.secondary',
                textTransform: 'capitalize',
                borderLeft: (theme) => `solid 1px ${theme.palette.divider}`,
              }}
            >
              {fDate(noon(month.startDate), 'MMM')}
            </Typography>
          ))
        )}

        {row(
          t('season_macrocycle'),
          34,
          bar(
            { id: 'macro', startDate, endDate },
            [name?.trim(), t('season_week_count', { count: allWeeks.length })].filter(Boolean).join(' · '),
            undefined,
            ['background.paper', 'text.primary']
          )
        )}

        {/* Muted: they are stages of the macrocycle, and look like mesocycles otherwise. */}
        {periods.length > 0 &&
          row(t('season_periods'), 26, [
            ...periods.map((period) =>
              bar(period, t(`season_period_${period.type}`), undefined, ['text.secondary', 'background.neutral'])
            ),
            cuts('periods', periods, PERIOD_DAYS),
          ])}

        {row(t('season_mesocycles'), 44, [
          ...mesocycles.map((block) =>
            bar(block, mesocycleName(block, t), onMesocycle && (() => onMesocycle(block)))
          ),
          cuts('mesocycles', mesocycles, MESOCYCLE_DAYS),
        ])}

        {showLoads &&
          mesocycles.some((block) => block.loads?.some(Boolean)) &&
          row(
            t('training_week_load'),
            30,
            mesocycles.flatMap((block) =>
              weeksOf(block.startDate, block.endDate).map((week, index) => {
                const load = block.loads?.[index];
                return (
                  load && (
                    <Tooltip key={`${block.id}${week.monday}`} title={t(`training_load_${load}`)}>
                      <Box sx={{ ...place(week), bottom: 2, px: '2px' }}>
                        <Box
                          sx={{
                            borderRadius: 0.5,
                            height: LOAD_HEIGHT[load],
                            bgcolor: `${LOAD_COLOR[load]}.main`,
                          }}
                        />
                      </Box>
                    </Tooltip>
                  )
                );
              })
            )
          )}

        {row(
          t('season_matches'),
          24,
          matches
            .filter((match) => match.date >= startDate && match.date <= endDate)
            .map((match) => (
              <Tooltip
                key={match.id}
                title={`${match.title} · ${fDate(noon(match.date), 'ddd D MMM')}`}
              >
                <Box
                  sx={{
                    position: 'absolute',
                    left: left(match.date),
                    top: 5,
                    ml: '-5px',
                    color: 'text.primary',
                  }}
                >
                  <Iconify icon="solar:football-bold" width={14} />
                </Box>
              </Tooltip>
            ))
        )}

        {plan.evaluationDates.length > 0 &&
          row(
            t('season_evaluations'),
            24,
            plan.evaluationDates
              .filter((day) => day >= startDate && day <= endDate)
              .map((day) => (
                <Tooltip
                  key={day}
                  title={`${t('season_evaluation')} · ${fDate(noon(day), 'D MMM')}`}
                >
                  <Box
                    sx={{
                      position: 'absolute',
                      left: left(day),
                      top: 5,
                      ml: '-5px',
                      color: 'secondary.main',
                    }}
                  >
                    <Iconify icon="solar:flag-bold" width={14} />
                  </Box>
                </Tooltip>
              ))
          )}

        {weeks &&
          row(
            t('season_weeks'),
            28,
            allWeeks.map((week) => {
              const planned = weeks.find(
                (item) => item.startDate <= week.endDate && item.endDate >= week.startDate
              );
              const text = t(
                planned ? `training_week_status_${planned.status}` : 'season_week_empty'
              );
              const label = `${rangeText(week)} · ${text}`;
              const color = planned && STATUS_COLOR[planned.status];
              return (
                <Tooltip key={week.monday} title={label}>
                  <ButtonBase
                    aria-label={label}
                    onClick={() => onWeek(planned || week)}
                    sx={{ ...place(week), top: 2, bottom: 2, px: '2px' }}
                  >
                    <Box
                      sx={{
                        width: 1,
                        height: 1,
                        borderRadius: 0.5,
                        border: (theme) => `solid 1px ${theme.palette.divider}`,
                        ...(planned && {
                          bgcolor: color === 'default' ? 'grey.500' : `${color}.main`,
                        }),
                      }}
                    />
                  </ButtonBase>
                </Tooltip>
              );
            })
          )}
      </Box>
    </Box>
  );
}

// ----------------------------------------------------------------------

// The cut between two blocks: dragged with the mouse or a finger, or moved a week at a time with the arrows.
function Cut({ left, label, onDrag, onStep }) {
  return (
    <Tooltip title={label}>
      <Box
        role="separator"
        tabIndex={0}
        aria-label={label}
        aria-orientation="vertical"
        onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
        onPointerMove={(event) =>
          event.currentTarget.hasPointerCapture(event.pointerId) && onDrag(event.clientX)
        }
        onKeyDown={(event) => {
          const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
          if (!step) return;
          event.preventDefault();
          onStep(step);
        }}
        sx={{
          left,
          top: 0,
          bottom: 0,
          zIndex: 1,
          width: 20,
          ml: '-10px',
          display: 'flex',
          cursor: 'col-resize',
          touchAction: 'none',
          position: 'absolute',
          alignItems: 'center',
          justifyContent: 'center',
          '&:hover > div, &:focus-visible > div': { bgcolor: 'text.primary' },
        }}
      >
        <Box
          sx={{
            width: 6,
            height: 0.7,
            borderRadius: 1,
            bgcolor: 'text.secondary',
            border: (theme) => `solid 1px ${theme.palette.background.paper}`,
          }}
        />
      </Box>
    </Tooltip>
  );
}
