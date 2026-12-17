import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import { alpha } from '@mui/material/styles';
import ButtonBase from '@mui/material/ButtonBase';
import IconButton from '@mui/material/IconButton';
import CardHeader from '@mui/material/CardHeader';

import { fDate } from 'src/utils/format-time';
import { matchLabel, matchScore } from 'src/utils/match-gallery';

import { Image } from 'src/components/image';
import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// The photos and videos of one match: a square grid; a click opens the viewer at that item. Editors (admin, coach)
// can add more and delete one.
export function MatchGalleryCard({ match, canEdit, onAdd, onOpen, onDelete }) {
  const { t } = useTranslation();

  const media = match.media || [];
  const score = matchScore(match);
  const subheader = [fDate(match.start_at), score].filter(Boolean).join(' · ');

  return (
    <Card>
      <CardHeader
        title={matchLabel(match)}
        subheader={subheader}
        action={
          <Stack direction="row" spacing={1} alignItems="center">
            <Label variant="soft" color="info">
              {t('gallery_items_count', { count: media.length })}
            </Label>
            {canEdit && (
              <Button
                size="small"
                variant="soft"
                startIcon={<Iconify icon="solar:upload-bold" />}
                onClick={() => onAdd(match)}
              >
                {t('gallery_add')}
              </Button>
            )}
          </Stack>
        }
        sx={{ '& .MuiCardHeader-action': { alignSelf: 'center' } }}
      />

      <Box
        sx={{
          p: 3,
          gap: 1.5,
          display: 'grid',
          gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(3, 1fr)', md: 'repeat(5, 1fr)' },
        }}
      >
        {media.map((item, index) => (
          <Box
            key={item.key}
            sx={{
              position: 'relative',
              borderRadius: 1.5,
              overflow: 'hidden',
              aspectRatio: '1 / 1',
              bgcolor: (theme) => theme.palette.background.neutral,
              '&:hover .gallery-delete': { opacity: 1 },
            }}
          >
            <ButtonBase
              onClick={() => onOpen(match, index)}
              aria-label={item.kind === 'video' ? t('gallery_play_video') : t('gallery_view_photo')}
              sx={{ width: 1, height: 1, display: 'block' }}
            >
              {item.kind === 'video' ? (
                <>
                  <Box
                    component="video"
                    src={`${item.url}#t=0.1`}
                    preload="metadata"
                    muted
                    playsInline
                    sx={{ width: 1, height: 1, objectFit: 'cover', display: 'block' }}
                  />
                  <Box
                    sx={{
                      inset: 0,
                      display: 'flex',
                      position: 'absolute',
                      alignItems: 'center',
                      justifyContent: 'center',
                      color: 'common.white',
                      bgcolor: (theme) => alpha(theme.palette.grey[900], 0.24),
                    }}
                  >
                    <Iconify icon="solar:play-circle-bold" width={48} />
                  </Box>
                </>
              ) : (
                <Image alt={matchLabel(match)} src={item.url} sx={{ width: 1, height: 1 }} />
              )}
            </ButtonBase>

            {canEdit && (
              <Tooltip title={t('gallery_delete')}>
                <IconButton
                  size="small"
                  className="gallery-delete"
                  onClick={() => onDelete(match, item)}
                  sx={{
                    top: 6,
                    right: 6,
                    position: 'absolute',
                    opacity: { xs: 1, md: 0 },
                    transition: (theme) => theme.transitions.create('opacity'),
                    color: 'common.white',
                    bgcolor: (theme) => alpha(theme.palette.grey[900], 0.48),
                    '&:hover': { bgcolor: (theme) => alpha(theme.palette.grey[900], 0.72) },
                  }}
                >
                  <Iconify icon="solar:trash-bin-trash-bold" width={18} />
                </IconButton>
              </Tooltip>
            )}
          </Box>
        ))}
      </Box>
    </Card>
  );
}
