import { toPng } from 'html-to-image';
import { useTranslation } from 'react-i18next';
import { useRef, useState, useCallback } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';

import { useBoolean } from 'src/hooks/use-boolean';

import { DashboardContent } from 'src/layouts/dashboard';
import {
  useGetMyPlayerCard,
  rotateMyPlayerCard,
  playerCardVerifyPath,
} from 'src/actions/player-card';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { PlayerCard } from '../player-card';

// ----------------------------------------------------------------------

export function MyPlayerCardView() {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const accountId = user?.activeAccountId;
  const { card, cardLoading, cardError } = useGetMyPlayerCard(accountId);

  const cardRef = useRef(null);
  const confirmRotate = useBoolean();
  const [downloading, setDownloading] = useState(false);
  const [rotating, setRotating] = useState(false);

  const verifyUrl = card?.token
    ? `${window.location.origin}${playerCardVerifyPath({
        accountId: card.accountId,
        userId: card.userId,
        token: card.token,
      })}`
    : null;

  const handleDownload = useCallback(async () => {
    if (!cardRef.current) return;
    setDownloading(true);
    try {
      const dataUrl = await toPng(cardRef.current, { cacheBust: true, pixelRatio: 3 });
      const link = document.createElement('a');
      link.download = `carnet-${(card?.name || 'jugador').replace(/\s+/g, '-').toLowerCase()}.png`;
      link.href = dataUrl;
      link.click();
    } catch (error) {
      console.error('Error generating card image:', error);
      toast.error(t('player_card_download_error'));
    } finally {
      setDownloading(false);
    }
  }, [card?.name, t]);

  const handleCopyLink = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(verifyUrl);
      toast.success(t('player_card_link_copied'));
    } catch {
      toast.error(t('player_card_link_copy_error'));
    }
  }, [verifyUrl, t]);

  const handleRotate = useCallback(async () => {
    setRotating(true);
    try {
      await rotateMyPlayerCard(accountId);
      toast.success(t('player_card_rotated'));
      confirmRotate.onFalse();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setRotating(false);
    }
  }, [accountId, confirmRotate, t]);

  const renderBody = () => {
    if (cardLoading || !accountId) {
      return (
        <Skeleton variant="rounded" sx={{ width: 1, maxWidth: 360, height: 620, mx: 'auto' }} />
      );
    }
    if (cardError || !card) {
      return (
        <EmptyContent
          filled
          title={t('player_card_unavailable')}
          description={cardError?.message}
          sx={{ py: 10 }}
        />
      );
    }
    return (
      <Stack spacing={3} alignItems="center">
        <PlayerCard ref={cardRef} card={card} verifyUrl={verifyUrl} />

        <Stack direction="row" spacing={1.5} sx={{ width: 1, maxWidth: 360 }}>
          <LoadingButton
            fullWidth
            variant="contained"
            loading={downloading}
            startIcon={<Iconify icon="solar:download-minimalistic-bold" />}
            onClick={handleDownload}
          >
            {t('player_card_download')}
          </LoadingButton>
          <Button
            fullWidth
            variant="soft"
            startIcon={<Iconify icon="solar:link-bold" />}
            onClick={handleCopyLink}
          >
            {t('player_card_copy_link')}
          </Button>
        </Stack>

        <Card sx={{ p: 2.5, width: 1, maxWidth: 360 }}>
          <Stack direction="row" spacing={1.5}>
            <Iconify
              icon="solar:hand-stars-bold-duotone"
              width={28}
              sx={{ color: 'primary.main', flexShrink: 0 }}
            />
            <Box>
              <Typography variant="subtitle2">{t('player_card_benefits_title')}</Typography>
              <Typography variant="body2" sx={{ color: 'text.secondary', mt: 0.5 }}>
                {t('player_card_benefits_body')}
              </Typography>
            </Box>
          </Stack>
        </Card>

        <Button
          size="small"
          color="inherit"
          variant="soft"
          startIcon={<Iconify icon="solar:refresh-bold" />}
          onClick={confirmRotate.onTrue}
        >
          {t('player_card_rotate')}
        </Button>
      </Stack>
    );
  };

  return (
    <DashboardContent maxWidth="sm">
      <CustomBreadcrumbs
        heading={t('player_card_nav')}
        links={[{ name: t('app'), href: paths.dashboard.root }, { name: t('player_card_nav') }]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      {renderBody()}

      <ConfirmDialog
        open={confirmRotate.value}
        onClose={confirmRotate.onFalse}
        title={t('player_card_rotate')}
        content={t('player_card_rotate_confirm')}
        action={
          <LoadingButton
            variant="contained"
            color="warning"
            loading={rotating}
            onClick={handleRotate}
          >
            {t('player_card_rotate_action')}
          </LoadingButton>
        }
      />
    </DashboardContent>
  );
}
