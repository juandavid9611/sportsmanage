import dayjs from 'dayjs';
import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Skeleton from '@mui/material/Skeleton';
import { useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';

import { useVerifyPlayerCard } from 'src/actions/player-card';

import { Iconify } from 'src/components/iconify';

import { cardPalette } from '../player-card';

// ----------------------------------------------------------------------

// A live clock on the result: a screenshot of an old "valid" screen shows a frozen time,
// so the cashier can tell a real check (seconds ticking) from a forwarded image.
function useNow() {
  const [now, setNow] = useState(() => dayjs());
  useEffect(() => {
    const id = setInterval(() => setNow(dayjs()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}

function StatusBanner({ color, icon, title, subtitle }) {
  return (
    <Stack
      direction="row"
      alignItems="center"
      spacing={1.5}
      sx={{ p: 2, borderRadius: 2, color: `${color}.darker`, bgcolor: `${color}.lighter` }}
    >
      <Iconify icon={icon} width={32} sx={{ color: `${color}.main`, flexShrink: 0 }} />
      <Box>
        <Typography variant="subtitle1" sx={{ fontWeight: 800 }}>
          {title}
        </Typography>
        {subtitle && <Typography variant="body2">{subtitle}</Typography>}
      </Box>
    </Stack>
  );
}

export function PlayerCardVerifyView({ accountId, userId, token }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const now = useNow();
  const { verified, verifyLoading, verifyRetrying, verifyUnavailable, verifyRetry } =
    useVerifyPlayerCard(accountId, userId, token);

  if (verifyLoading) {
    return <Skeleton variant="rounded" sx={{ width: 1, height: 420 }} />;
  }

  if (verifyUnavailable) {
    return (
      <Card sx={{ p: 3 }}>
        <Stack spacing={2}>
          <StatusBanner
            color="info"
            icon="solar:cloud-cross-bold"
            title={t('player_card_verify_unavailable')}
            subtitle={t('player_card_verify_unavailable_hint')}
          />
          <Button
            variant="contained"
            onClick={verifyRetry}
            disabled={verifyRetrying}
            startIcon={<Iconify icon="solar:restart-bold" />}
          >
            {t('player_card_verify_retry')}
          </Button>
        </Stack>
      </Card>
    );
  }

  if (!verified) {
    return (
      <Card sx={{ p: 3 }}>
        <StatusBanner
          color="error"
          icon="solar:close-circle-bold"
          title={t('player_card_verify_invalid')}
          subtitle={t('player_card_verify_invalid_hint')}
        />
      </Card>
    );
  }

  const { primary, onPrimary } = cardPalette(verified.club, theme);

  return (
    <Card sx={{ p: 3 }}>
      <Stack spacing={3}>
        <StatusBanner
          color={verified.active ? 'success' : 'warning'}
          icon={verified.active ? 'solar:verified-check-bold' : 'solar:danger-triangle-bold'}
          title={verified.active ? t('player_card_verify_valid') : t('player_card_verify_inactive')}
          subtitle={
            verified.active
              ? t('player_card_verify_valid_hint')
              : t('player_card_verify_inactive_hint')
          }
        />

        <Stack alignItems="center" spacing={1}>
          <Avatar
            src={verified.avatarUrl || undefined}
            alt={verified.name}
            sx={{ width: 120, height: 120, fontSize: 40, bgcolor: primary, color: onPrimary }}
          >
            {verified.name?.[0]}
          </Avatar>
          <Typography variant="h5" sx={{ textAlign: 'center', fontWeight: 800 }}>
            {verified.name}
          </Typography>
        </Stack>

        <Divider sx={{ borderStyle: 'dashed' }} />

        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Avatar
            src={verified.club?.logoUrl || undefined}
            alt={verified.club?.name}
            sx={{ width: 44, height: 44 }}
          >
            {verified.club?.name?.[0]}
          </Avatar>
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="subtitle1" noWrap>
              {verified.club?.name}
            </Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {(verified.categories || []).map((c) => c.name).join(' · ') ||
                t('player_card_no_category')}
              {verified.shirtNumber ? ` · #${verified.shirtNumber}` : ''}
            </Typography>
          </Box>
        </Stack>

        <Stack
          alignItems="center"
          spacing={0.5}
          sx={{ p: 1.5, borderRadius: 1.5, bgcolor: (th) => th.palette.background.neutral }}
        >
          {/* The server's time of this check is the proof; the ticking clock tells a live screen from a screenshot. */}
          <Stack direction="row" alignItems="center" spacing={1}>
            <Iconify icon="solar:verified-check-bold" sx={{ color: 'text.secondary' }} />
            <Typography variant="subtitle2" sx={{ fontVariantNumeric: 'tabular-nums' }}>
              {t('player_card_verify_checked_at')}{' '}
              {verified.verifiedAt ? dayjs(verified.verifiedAt).format('DD/MM/YYYY HH:mm:ss') : '-'}
            </Typography>
          </Stack>
          <Stack direction="row" alignItems="center" spacing={1}>
            <Iconify icon="solar:clock-circle-bold" width={16} sx={{ color: 'text.disabled' }} />
            <Typography
              variant="caption"
              sx={{ color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}
            >
              {t('player_card_verify_now')} {now.format('HH:mm:ss')}
            </Typography>
          </Stack>
        </Stack>
      </Stack>
    </Card>
  );
}
