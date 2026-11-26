import { toast } from 'sonner';
import { useState, useCallback } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import { alpha } from '@mui/material/styles';
import Checkbox from '@mui/material/Checkbox';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { toParticipationPatch } from 'src/utils/club-event-view';
import { canEditStats, isForbiddenError } from 'src/utils/stat-permissions';

import { patchParticipation } from 'src/actions/club-events';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Iconify } from 'src/components/iconify';

import { IncrementerButton } from './components/incrementer-button';

// ----------------------------------------------------------------------

// "Asistencia y estadísticas": the attendance records of an event (toClubEventView `attendance`), one row per
// person; every toggle and counter writes ONE field of that person's participation.
export function ClubEventAttendanceCard({ clubEventId, attendance: initialAttendance }) {
  const { t } = useTranslation();
  const [attendance, setAttendance] = useState(initialAttendance);
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  // Only admins and coaches edit stats (the API refuses everybody else): players see the numbers read-only.
  const canEdit = canEditStats(workspaceRole);

  const handleClick = useCallback(
    async (person, field, newValue) => {
      if (!canEdit) return;
      try {
        await patchParticipation(
          clubEventId,
          person.personId,
          toParticipationPatch(field, newValue),
          selectedWorkspace?.id
        );
      } catch (error) {
        toast.error(
          t(isForbiddenError(error) ? 'label_stats_admin_coach_only' : 'label_error_updating_player')
        );
        console.error(error);
        return;
      }
      setAttendance((prev) =>
        prev.map((p) => (p.personId === person.personId ? { ...p, [field]: newValue } : p))
      );
    },
    [canEdit, clubEventId, selectedWorkspace?.id, t]
  );

  const maxGoals = Math.max(...attendance.map((p) => p.goals), 1);
  const present = attendance.filter((p) => p.attended).length;
  const notPresent = attendance.length - present;

  return (
    <Card>
      {/* Header summary */}
      <Stack
        direction="row"
        alignItems="center"
        justifyContent="space-between"
        sx={{ px: 2.5, py: 2, bgcolor: (theme) => alpha(theme.palette.grey[500], 0.04) }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Iconify icon="mdi:account-group" width={20} sx={{ color: 'primary.main' }} />
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            {t('label_attendance_and_stats')}
          </Typography>
        </Stack>
        <Stack direction="row" spacing={1}>
          <Chip
            label={`${present} ${t('label_confirmed_plural')}`}
            size="small"
            color="success"
            variant="soft"
            sx={{ fontWeight: 700 }}
          />
          {notPresent > 0 && (
            <Chip
              label={`${notPresent} ${t('label_pending_plural')}`}
              size="small"
              color="warning"
              variant="soft"
              sx={{ fontWeight: 700 }}
            />
          )}
        </Stack>
      </Stack>

      <Divider />

      {/* Column labels */}
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: '44px 1fr 90px 100px 80px 80px',
          gap: 1,
          px: 2.5,
          py: 1,
          bgcolor: (theme) => alpha(theme.palette.grey[500], 0.04),
          borderBottom: (theme) => `1px solid ${alpha(theme.palette.grey[500], 0.1)}`,
        }}
      >
        {[
          '',
          t('word_player'),
          t('label_contribution'),
          t('label_goals_assists_short'),
          t('label_incidents'),
          t('status'),
        ].map((h) => (
          <Typography
            key={h}
            variant="caption"
            sx={{
              fontWeight: 700,
              color: 'text.disabled',
              letterSpacing: 0.4,
              fontSize: '0.65rem',
            }}
          >
            {h.toUpperCase()}
          </Typography>
        ))}
      </Box>

      {/* Player rows */}
      <Stack divider={<Divider sx={{ mx: 2.5 }} />}>
        {attendance.map((person) => (
          <PlayerRow
            key={person.personId}
            person={person}
            maxGoals={maxGoals}
            canEdit={canEdit}
            onSelected={(field, val) => handleClick(person, field, val)}
          />
        ))}
      </Stack>
    </Card>
  );
}

// ── PlayerRow ──────────────────────────────────────────────────────────

function PlayerRow({ person, maxGoals, canEdit, onSelected }) {
  const { t } = useTranslation();
  const contribution = person.goals + person.assists;
  const maxContrib = maxGoals + 3; // rough scale ceiling

  return (
    <Box
      sx={{
        display: 'grid',
        gridTemplateColumns: '44px 1fr 90px 100px 80px 80px',
        gap: 1,
        alignItems: 'center',
        px: 2.5,
        py: 1.25,
        transition: 'background 0.15s',
        '&:hover': { bgcolor: (theme) => alpha(theme.palette.grey[500], 0.04) },
      }}
    >
      {/* Avatar */}
      <Box sx={{ position: 'relative' }}>
        <Avatar
          alt={person.name}
          sx={{ width: 36, height: 36, fontSize: '0.85rem', fontWeight: 700 }}
        >
          {person.name?.charAt(0)}
        </Avatar>
        {person.mvp && (
          <Box
            sx={{
              position: 'absolute',
              bottom: -2,
              right: -2,
              width: 14,
              height: 14,
              borderRadius: '50%',
              bgcolor: 'warning.main',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              border: '2px solid',
              borderColor: 'background.paper',
            }}
          >
            <Iconify icon="solar:star-bold" width={7} sx={{ color: 'white' }} />
          </Box>
        )}
      </Box>

      {/* Name + contribution bar */}
      <Stack spacing={0.5} sx={{ minWidth: 0 }}>
        <Typography variant="body2" noWrap sx={{ fontWeight: 700, lineHeight: 1 }}>
          {person.name}
        </Typography>
        <Stack direction="row" alignItems="center" spacing={0.75}>
          <LinearProgress
            variant="determinate"
            value={contribution > 0 ? Math.min((contribution / maxContrib) * 100, 100) : 0}
            sx={{
              width: 56,
              height: 3,
              borderRadius: 2,
              bgcolor: (theme) => alpha(theme.palette.grey[500], 0.1),
              '& .MuiLinearProgress-bar': {
                borderRadius: 2,
                bgcolor: person.mvp ? 'warning.main' : 'primary.main',
              },
            }}
          />
          {contribution > 0 && (
            <Typography
              variant="caption"
              sx={{ color: 'text.disabled', fontSize: '0.6rem', fontWeight: 700 }}
            >
              {contribution}pts
            </Typography>
          )}
        </Stack>
      </Stack>

      {/* Contribution bar (big) — hidden on small, colspanned visually */}
      <Stack direction="row" alignItems="center" spacing={0.5}>
        {person.goals > 0 && (
          <Chip
            icon={<Iconify icon="mdi:soccer" width={12} />}
            label={person.goals}
            size="small"
            color="primary"
            variant="soft"
            sx={{
              height: 20,
              fontSize: '0.68rem',
              fontWeight: 800,
              '& .MuiChip-icon': { ml: 0.5 },
            }}
          />
        )}
        {person.assists > 0 && (
          <Chip
            icon={<Iconify icon="mdi:shoe-cleat" width={12} />}
            label={person.assists}
            size="small"
            color="warning"
            variant="soft"
            sx={{
              height: 20,
              fontSize: '0.68rem',
              fontWeight: 800,
              '& .MuiChip-icon': { ml: 0.5 },
            }}
          />
        )}
        {person.goals === 0 && person.assists === 0 && (
          <Typography variant="caption" sx={{ color: 'text.disabled' }}>
            —
          </Typography>
        )}
      </Stack>

      {/* Goals + assists incrementers */}
      <Stack spacing={0.5}>
        <Stack direction="row" alignItems="center" spacing={0.5}>
          <Iconify icon="mdi:soccer" width={11} sx={{ color: 'primary.main', flexShrink: 0 }} />
          <IncrementerButton
            name="goals"
            quantity={person.goals}
            disabledDecrease={!canEdit || person.goals <= 0}
            disabledIncrease={!canEdit || person.goals >= 20}
            onIncrease={() => onSelected('goals', person.goals + 1)}
            onDecrease={() => onSelected('goals', person.goals - 1)}
          />
        </Stack>
        <Stack direction="row" alignItems="center" spacing={0.5}>
          <Iconify icon="mdi:shoe-cleat" width={11} sx={{ color: 'warning.main', flexShrink: 0 }} />
          <IncrementerButton
            name="assists"
            quantity={person.assists}
            disabledDecrease={!canEdit || person.assists <= 0}
            disabledIncrease={!canEdit || person.assists >= 20}
            onIncrease={() => onSelected('assists', person.assists + 1)}
            onDecrease={() => onSelected('assists', person.assists - 1)}
          />
        </Stack>
      </Stack>

      {/* Incidents */}
      <Stack direction="row" alignItems="center" spacing={0.25}>
        <Tooltip title="MVP">
          <Checkbox
            size="small"
            color="warning"
            checked={person.mvp}
            disabled={!canEdit}
            icon={<Iconify icon="solar:star-outline" width={16} />}
            checkedIcon={<Iconify icon="solar:star-bold" width={16} />}
            onClick={() => onSelected('mvp', !person.mvp)}
            sx={{ p: 0.5 }}
          />
        </Tooltip>
        <Tooltip title={t('label_late_arrival')}>
          <Checkbox
            size="small"
            color="info"
            checked={person.late}
            disabled={!canEdit}
            icon={<Iconify icon="mdi:clock-alert-outline" width={16} />}
            checkedIcon={<Iconify icon="mdi:clock-alert" width={16} />}
            onClick={() => onSelected('late', !person.late)}
            sx={{ p: 0.5 }}
          />
        </Tooltip>
        <Tooltip title={t('label_yellow_card_singular')}>
          <Checkbox
            size="small"
            color="warning"
            checked={person.yellowCard}
            disabled={!canEdit}
            icon={<Iconify icon="mdi:card-outline" width={16} />}
            checkedIcon={<Iconify icon="mdi:card" width={16} />}
            onClick={() => onSelected('yellowCard', !person.yellowCard)}
            sx={{ p: 0.5 }}
          />
        </Tooltip>
        <Tooltip title={t('label_red_card_singular')}>
          <Checkbox
            size="small"
            color="error"
            checked={person.redCard}
            disabled={!canEdit}
            icon={<Iconify icon="mdi:card-remove-outline" width={16} />}
            checkedIcon={<Iconify icon="mdi:card-remove" width={16} />}
            onClick={() => onSelected('redCard', !person.redCard)}
            sx={{ p: 0.5 }}
          />
        </Tooltip>
      </Stack>

      {/* Status */}
      <Button
        size="small"
        disabled={!canEdit}
        variant={person.attended ? 'soft' : 'outlined'}
        color={person.attended ? 'success' : 'inherit'}
        startIcon={person.attended ? <Iconify icon="eva:checkmark-fill" width={14} /> : null}
        onClick={() => onSelected('attended', !person.attended)}
        sx={{ fontSize: '0.7rem', fontWeight: 700, minWidth: 0, px: 1.25, py: 0.5 }}
      >
        {person.attended ? t('label_confirmed_abbr') : t('label_approve')}
      </Button>
    </Box>
  );
}
