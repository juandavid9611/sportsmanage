import { forwardRef } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import { useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

const HEX_RE = /^#?([0-9a-f]{6})$/i;

function relativeLuminance(hex) {
  const match = HEX_RE.exec(hex || '');
  if (!match) return null;
  const channel = (offset) => {
    const v = parseInt(match[1].slice(offset, offset + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(2) + 0.0722 * channel(4);
}

// Club colors are free text set by each admin: fall back to the theme when missing or invalid,
// and pick white or near-black text by luminance so a light brand color stays readable.
export function cardPalette(club, theme) {
  const primary = HEX_RE.test(club?.primaryColor || '')
    ? `#${HEX_RE.exec(club.primaryColor)[1]}`
    : theme.palette.primary.darker;
  const secondary = HEX_RE.test(club?.secondaryColor || '')
    ? `#${HEX_RE.exec(club.secondaryColor)[1]}`
    : theme.palette.primary.main;
  const lum = relativeLuminance(primary);
  const onPrimary =
    lum !== null && lum > 0.45 ? theme.palette.grey[900] : theme.palette.common.white;
  return { primary, secondary, onPrimary };
}

function initials(name) {
  return (name || '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('');
}

function InfoItem({ label, value }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography
        variant="caption"
        sx={{
          color: 'text.disabled',
          textTransform: 'uppercase',
          letterSpacing: 0.6,
          fontWeight: 600,
        }}
      >
        {label}
      </Typography>
      <Typography variant="subtitle2" noWrap>
        {value || '—'}
      </Typography>
    </Box>
  );
}

// ----------------------------------------------------------------------

export const PlayerCard = forwardRef(({ card, verifyUrl, sx }, ref) => {
  const { t } = useTranslation();
  const theme = useTheme();
  const { primary, secondary, onPrimary } = cardPalette(card.club, theme);
  const categories = (card.categories || []).map((c) => c.name).join(' · ');

  return (
    <Box
      ref={ref}
      sx={{
        width: 1,
        maxWidth: 360,
        mx: 'auto',
        borderRadius: 3,
        overflow: 'hidden',
        bgcolor: 'background.paper',
        boxShadow: theme.customShadows?.z24,
        ...sx,
      }}
    >
      {/* Header in the club's colors */}
      <Box
        sx={{
          position: 'relative',
          px: 3,
          pt: 2.5,
          pb: 7,
          color: onPrimary,
          background: `linear-gradient(135deg, ${primary} 0%, ${secondary} 100%)`,
        }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Avatar
            src={card.club?.logoUrl || undefined}
            alt={card.club?.name}
            imgProps={{ crossOrigin: 'anonymous' }}
            sx={{ width: 40, height: 40, bgcolor: 'common.white', color: primary, fontWeight: 800 }}
          >
            {initials(card.club?.name)}
          </Avatar>
          <Box sx={{ minWidth: 0, flexGrow: 1 }}>
            <Typography variant="subtitle1" noWrap sx={{ fontWeight: 800, lineHeight: 1.2 }}>
              {card.club?.name}
            </Typography>
            <Typography
              variant="caption"
              sx={{ opacity: 0.8, textTransform: 'uppercase', letterSpacing: 1.2, fontWeight: 600 }}
            >
              {t('player_card_title')}
            </Typography>
          </Box>
          {card.shirtNumber && (
            <Typography variant="h3" sx={{ fontWeight: 900, opacity: 0.9, lineHeight: 1 }}>
              {card.shirtNumber}
            </Typography>
          )}
        </Stack>
      </Box>

      {/* Photo overlapping the header */}
      <Stack alignItems="center" sx={{ mt: -6, px: 3 }}>
        <Avatar
          src={card.avatarUrl || undefined}
          alt={card.name}
          imgProps={{ crossOrigin: 'anonymous' }}
          sx={{
            width: 104,
            height: 104,
            fontSize: 36,
            border: `4px solid ${theme.palette.background.paper}`,
            bgcolor: primary,
            color: onPrimary,
          }}
        >
          {initials(card.name)}
        </Avatar>

        <Typography variant="h5" sx={{ mt: 1.5, textAlign: 'center', fontWeight: 800 }}>
          {card.name}
        </Typography>
        {categories && (
          <Typography variant="body2" sx={{ color: 'text.secondary', textAlign: 'center' }}>
            {categories}
          </Typography>
        )}
        <Label
          variant="soft"
          color={card.active ? 'success' : 'error'}
          startIcon={
            <Iconify icon={card.active ? 'solar:verified-check-bold' : 'solar:danger-bold'} />
          }
          sx={{ mt: 1.5 }}
        >
          {card.active ? t('player_card_active') : t('player_card_inactive')}
        </Label>
      </Stack>

      <Box
        sx={{
          mx: 3,
          mt: 2.5,
          p: 2,
          borderRadius: 2,
          display: 'grid',
          gap: 1.5,
          gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
          bgcolor: (th) => th.palette.background.neutral,
        }}
      >
        <InfoItem label={t('identity_card')} value={card.identityCardNumber} />
        <InfoItem label={t('rh')} value={card.rh} />
        <InfoItem label={t('eps')} value={card.eps} />
        <InfoItem label={t('shirt_number')} value={card.shirtNumber} />
      </Box>

      {verifyUrl && (
        <Stack alignItems="center" spacing={1} sx={{ px: 3, pt: 2.5, pb: 3 }}>
          <Box sx={{ p: 1.5, borderRadius: 2, bgcolor: 'common.white', lineHeight: 0 }}>
            <QRCodeSVG value={verifyUrl} size={148} level="M" fgColor="#111111" bgColor="#FFFFFF" />
          </Box>
          <Typography
            variant="caption"
            sx={{ color: 'text.secondary', textAlign: 'center', maxWidth: 260 }}
          >
            {t('player_card_scan_hint')}
          </Typography>
        </Stack>
      )}
    </Box>
  );
});
