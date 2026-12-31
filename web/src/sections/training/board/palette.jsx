import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Dialog from '@mui/material/Dialog';
import Tooltip from '@mui/material/Tooltip';
import ButtonBase from '@mui/material/ButtonBase';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';

import { Iconify } from 'src/components/iconify';

import { ToolPreview } from './tool-preview';
import { CATEGORIES, TOOL_CONFIG } from './config';

// ----------------------------------------------------------------------
// Everything that can be put on the board, always in sight. With room it is a column next to the pitch; without it, a
// strip over it that slides sideways.

export const WIDE = '@container (min-width: 900px)';

function Tool({ value, active, named, onChoose }) {
  const { t } = useTranslation();
  const label = t(TOOL_CONFIG[value].labelKey);
  const button = (
    <ButtonBase
      aria-label={label}
      aria-pressed={active}
      onClick={(event) => onChoose(event, active ? 'select' : value)}
      sx={{
        p: 0.25,
        flexShrink: 0,
        borderRadius: 1,
        border: '2px solid',
        borderColor: active ? 'primary.main' : 'transparent',
        '&:hover': { bgcolor: 'action.hover' },
        '&:focus-visible': { borderColor: 'primary.main' },
        ...(named && {
          pr: 1,
          gap: 1,
          minHeight: 34,
          justifyContent: 'flex-start',
          ...(active && { bgcolor: 'action.selected' }),
        }),
      }}
    >
      <ToolPreview tool={value} />
      {named && (
        <Typography variant="caption" noWrap sx={{ fontWeight: 'fontWeightMedium' }}>
          {label}
        </Typography>
      )}
    </ButtonBase>
  );
  return named ? button : <Tooltip title={label}>{button}</Tooltip>;
}

export function Palette({ categories, tool, onChoose, extra }) {
  const { t } = useTranslation();
  const [glossary, setGlossary] = useState(false);

  return (
    <Box
      sx={{
        gap: 2,
        display: 'flex',
        overflowX: 'auto',
        pb: 0.5,
        // Both strips go over the pitch; with room, the arrows are on its other side.
        order: -1,
        [WIDE]: { order: categories.includes('arrows') ? 2 : 0, gap: 1.5, flexShrink: 0, overflow: 'visible', flexDirection: 'column' },
      }}
    >
      {CATEGORIES.filter(({ key }) => categories.includes(key)).map(({ key, labelKey, tools }) => {
        const named = key === 'arrows';
        return (
          <Box key={key} role="group" aria-label={t(labelKey)} sx={{ flexShrink: 0 }}>
            <Stack direction="row" alignItems="center" spacing={0.5} sx={{ minHeight: 28 }}>
              <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 'fontWeightSemiBold' }}>
                {t(labelKey)}
              </Typography>
              {extra?.[key]}
              {named && (
                <Tooltip title={t('board_glossary')}>
                  <IconButton size="small" aria-label={t('board_glossary')} onClick={() => setGlossary(true)}>
                    <Iconify icon="solar:question-circle-bold" width={18} />
                  </IconButton>
                </Tooltip>
              )}
            </Stack>
            <Box
              sx={{
                gap: 0.25,
                display: 'flex',
                [WIDE]: named
                  ? { flexDirection: 'column', alignItems: 'stretch' }
                  : { width: 200, flexWrap: 'wrap' },
              }}
            >
              {tools.map((value) => (
                <Tool key={value} value={value} named={named} active={tool === value} onChoose={onChoose} />
              ))}
            </Box>
          </Box>
        );
      })}

      <Dialog fullWidth maxWidth="xs" open={glossary} onClose={() => setGlossary(false)}>
        <DialogTitle sx={{ pb: 1 }}>
          {t('board_glossary')}
          <IconButton
            aria-label={t('close')}
            onClick={() => setGlossary(false)}
            sx={{ top: 16, right: 16, position: 'absolute' }}
          >
            <Iconify icon="mingcute:close-line" />
          </IconButton>
        </DialogTitle>
        <DialogContent sx={{ pb: 3 }}>
          <Stack spacing={2}>
            {CATEGORIES.find(({ key }) => key === 'arrows').tools.map((value) => (
              <Stack key={value} direction="row" spacing={2} alignItems="center">
                <ToolPreview tool={value} />
                <div>
                  <Typography variant="subtitle2">{t(TOOL_CONFIG[value].labelKey)}</Typography>
                  <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                    {t(`board_about_${value}`)}
                  </Typography>
                </div>
              </Stack>
            ))}
          </Stack>
        </DialogContent>
      </Dialog>
    </Box>
  );
}
