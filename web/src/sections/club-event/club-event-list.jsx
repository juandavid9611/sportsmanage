import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import { alpha } from '@mui/material/styles';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fDate, fTime } from 'src/utils/format-time';

import { Iconify } from 'src/components/iconify';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

function resultOf(scores) {
  if (!scores || scores.home == null || scores.away == null) return null;
  if (scores.home > scores.away) return 'win';
  if (scores.home < scores.away) return 'loss';
  return 'draw';
}

// label values below are i18n keys, resolved via t() at render time.
const RESULT_CONFIG = {
  win: { color: 'success.main', border: 'success.main', label: 'label_result_abbr_win' },
  draw: { color: 'warning.main', border: 'warning.main', label: 'label_result_abbr_draw' },
  loss: { color: 'error.main', border: 'error.main', label: 'label_result_abbr_loss' },
};

// ----------------------------------------------------------------------

function MatchRow({ clubEvent }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { user } = useAuthContext();

  const result = resultOf(clubEvent.scores);
  const cfg = result ? RESULT_CONFIG[result] : null;
  const attendanceCount = clubEvent.attendance?.length || 0;
  const userAttends =
    !!user?.sub && (clubEvent.attendance || []).some((p) => p.userId === user.sub);
  const startDate = clubEvent.available?.startDate;

  return (
    <Card
      onClick={() => router.push(paths.dashboard.events.details(clubEvent.id))}
      sx={{
        px: 2.5,
        py: 1.75,
        cursor: 'pointer',
        borderLeft: (theme) =>
          `3px solid ${cfg ? theme.palette[result === 'win' ? 'success' : result === 'loss' ? 'error' : 'warning'].main : alpha(theme.palette.grey[500], 0.24)}`,
        transition: 'box-shadow 0.2s',
        '&:hover': { boxShadow: (theme) => theme.shadows[4] },
      }}
    >
      <Stack direction="row" alignItems="center" spacing={2}>
        {/* Date */}
        <Box sx={{ width: 52, flexShrink: 0, textAlign: 'center' }}>
          <Typography variant="subtitle2" fontWeight={700} lineHeight={1}>
            {startDate ? fDate(startDate, 'DD MMM') : '—'}
          </Typography>
          <Typography variant="caption" sx={{ color: 'text.disabled' }}>
            {startDate ? fTime(startDate) : ''}
          </Typography>
        </Box>

        {/* Match name + location */}
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="subtitle2" fontWeight={600} noWrap>
            {clubEvent.name}
          </Typography>
          {clubEvent.location && (
            <Stack direction="row" alignItems="center" spacing={0.5} sx={{ mt: 0.25 }}>
              <Iconify
                icon="mingcute:location-fill"
                width={12}
                sx={{ color: 'text.disabled', flexShrink: 0 }}
              />
              <Typography variant="caption" sx={{ color: 'text.secondary' }} noWrap>
                {clubEvent.location}
              </Typography>
            </Stack>
          )}
        </Box>

        {/* Score */}
        {result ? (
          <Stack alignItems="center" spacing={0.5} sx={{ flexShrink: 0 }}>
            <Chip
              label={`${clubEvent.scores.home} — ${clubEvent.scores.away}`}
              size="small"
              sx={{
                fontWeight: 700,
                fontSize: '0.8rem',
                bgcolor: (theme) =>
                  alpha(
                    theme.palette[
                      result === 'win' ? 'success' : result === 'loss' ? 'error' : 'warning'
                    ].main,
                    0.1
                  ),
                color: cfg.color,
                border: 'none',
              }}
            />
            <Typography
              variant="caption"
              sx={{ color: cfg.color, fontWeight: 700, fontSize: '0.65rem', lineHeight: 1 }}
            >
              {t(
                result === 'win'
                  ? 'label_match_result_win'
                  : result === 'loss'
                    ? 'label_match_result_loss'
                    : 'label_match_result_draw'
              )}
            </Typography>
          </Stack>
        ) : (
          <Typography variant="caption" sx={{ color: 'text.disabled', flexShrink: 0 }}>
            {t('label_match_result_pending')}
          </Typography>
        )}

        {/* Attendance */}
        <Stack
          direction="row"
          alignItems="center"
          spacing={0.5}
          sx={{ flexShrink: 0, minWidth: 56 }}
        >
          <Iconify
            icon="solar:users-group-rounded-bold"
            width={14}
            sx={{ color: userAttends ? 'success.main' : 'text.disabled' }}
          />
          <Typography
            variant="caption"
            sx={{
              color: userAttends ? 'success.main' : 'text.secondary',
              fontWeight: userAttends ? 700 : 400,
            }}
          >
            {attendanceCount}
          </Typography>
          {userAttends && (
            <Iconify icon="eva:checkmark-fill" width={12} sx={{ color: 'success.main' }} />
          )}
        </Stack>

        <Iconify
          icon="eva:arrow-ios-forward-fill"
          width={18}
          sx={{ color: 'text.disabled', flexShrink: 0 }}
        />
      </Stack>
    </Card>
  );
}

// ----------------------------------------------------------------------

export function ClubEventList({ clubEvents }) {
  if (!clubEvents.length) return null;

  return (
    <Stack spacing={1}>
      {clubEvents.map((clubEvent) => (
        <MatchRow key={clubEvent.id} clubEvent={clubEvent} />
      ))}
    </Stack>
  );
}
