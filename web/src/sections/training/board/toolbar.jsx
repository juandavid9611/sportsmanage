import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { WIDE } from './palette';
import { ArrowFields } from './arrow-fields';
import { PlayerFields } from './player-fields';
import { HsvColorPicker } from '../hsv-color-picker';
import {
  TOOL_CONFIG,
  PLAYER_TYPES,
  ZONE_STYLE_OPTIONS,
} from './config';

// ----------------------------------------------------------------------

// What to do with the chosen tool.
function hintOf(tool) {
  if (tool === 'arrow_link') return 'board_link_hint';
  if (tool === 'zone_polygon') return 'board_hint_polygon';
  if (tool === 'freehand' || tool.startsWith('zone_')) return 'board_hint_drag';
  return tool.startsWith('arrow_') ? 'board_hint_arrow' : 'board_hint_place';
}

const COLORED_MATERIAL = ['marker', 'plate', 'bibs', 'text'];

export function BoardToolbar({
  tool,
  onToolChange,
  pitchControl,
  menus,
  multiple,
  onMultiple,
  onSelectAll,
  onDuplicate,
  canUndo,
  onUndo,
  canRedo,
  onRedo,
  selectedCount,
  onDelete,
  onClear,
  onExportImage,
  selectedToken,
  onTokenChange,
  selectedArrow,
  onArrowChange,
  onStraighten,
  selectedZone,
  onZoneChange,
  freehandColor,
  onFreehandColorChange,
}) {
  const { t } = useTranslation();
  const selecting = tool === 'select';

  return (
    <Stack spacing={1}>
      <Stack
        direction="row"
        alignItems="center"
        sx={{
          gap: 1,
          overflowX: 'auto',
          '& > *': { flexShrink: 0 },
          [WIDE]: { flexWrap: 'wrap', overflow: 'visible' },
        }}
      >
        <Button
          size="small"
          variant={selecting ? 'contained' : 'soft'}
          aria-pressed={selecting}
          onClick={(event) => onToolChange(event, 'select')}
          startIcon={<Iconify icon="mdi:cursor-move" />}
        >
          {t('label_select_move')}
        </Button>

        {pitchControl}

        <Tooltip title={t('label_undo')}>
          <span>
            <IconButton size="small" disabled={!canUndo} onClick={onUndo}>
              <Iconify icon="mdi:undo" />
            </IconButton>
          </span>
        </Tooltip>

        <Tooltip title={t('label_redo')}>
          <span>
            <IconButton size="small" disabled={!canRedo} onClick={onRedo}>
              <Iconify icon="mdi:redo" />
            </IconButton>
          </span>
        </Tooltip>

        {menus}

        <Tooltip title={t('label_clear_board')}>
          <IconButton size="small" onClick={onClear}>
            <Iconify icon="solar:restart-bold" />
          </IconButton>
        </Tooltip>

        <Tooltip title={t('label_export_image')}>
          <IconButton size="small" onClick={onExportImage}>
            <Iconify icon="solar:download-minimalistic-bold" />
          </IconButton>
        </Tooltip>
      </Stack>

      {/* Always there, so the pitch does not jump when something is chosen. */}
      <Stack
        direction="row"
        flexWrap="wrap"
        gap={1}
        alignItems="center"
        sx={{ px: 1.5, py: 0.5, minHeight: 48, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
      >
        {!selectedCount && (
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {selecting ? t('board_select_hint') : `${t(TOOL_CONFIG[tool].labelKey)}: ${t(hintOf(tool))}`}
          </Typography>
        )}
        {selecting && !selectedCount && (
          <Button size="small" color="inherit" onClick={onSelectAll}>
            {t('board_select_all')}
          </Button>
        )}
        {selectedCount > 0 && (
          <>
            <Typography variant="subtitle2">{t('board_selected', { count: selectedCount })}</Typography>
            <Button
              size="small"
              variant="soft"
              color="error"
              onClick={onDelete}
              startIcon={<Iconify icon="solar:trash-bin-trash-bold" />}
            >
              {t('delete')}
            </Button>
            <Button
              size="small"
              variant="soft"
              color="inherit"
              onClick={onDuplicate}
              startIcon={<Iconify icon="mdi:content-duplicate" />}
            >
              {t('board_duplicate')}
            </Button>
          </>
        )}
        {selecting && (
          <Button
            size="small"
            variant="soft"
            aria-pressed={multiple}
            color={multiple ? 'primary' : 'inherit'}
            onClick={() => onMultiple(!multiple)}
            startIcon={<Iconify icon={multiple ? 'mdi:checkbox-marked-outline' : 'mdi:checkbox-multiple-blank-outline'} />}
          >
            {t('board_multiple')}
          </Button>
        )}

        {selectedToken && PLAYER_TYPES.includes(selectedToken.type) && (
          <PlayerFields token={selectedToken} onChange={onTokenChange} />
        )}

        {COLORED_MATERIAL.includes(selectedToken?.type) && (
          <Stack direction="row" spacing={0.5} alignItems="center">
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_color')}
            </Typography>
            <HsvColorPicker
              value={selectedToken.color || TOOL_CONFIG[selectedToken.type].color}
              onChange={(color) => onTokenChange({ color })}
            />
          </Stack>
        )}

        {selectedToken?.type === 'text' && (
          <TextField
            autoFocus
            size="small"
            label={t('label_text')}
            value={selectedToken.label || ''}
            onChange={(event) => onTokenChange({ label: event.target.value.slice(0, 40) })}
            sx={{ width: 220 }}
          />
        )}

        {selectedArrow && (
          <ArrowFields key={selectedArrow.id} arrow={selectedArrow} onChange={onArrowChange} onStraighten={onStraighten} />
        )}

        {selectedZone && (
          <Stack direction="row" spacing={1} alignItems="center">
            <Stack direction="row" spacing={0.5} alignItems="center">
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('label_color')}
              </Typography>
              <HsvColorPicker
                value={selectedZone.color}
                onChange={(color) => onZoneChange({ color })}
              />
            </Stack>
            <ToggleButtonGroup
              exclusive
              size="small"
              value={selectedZone.style || 'solid'}
              onChange={(_, next) => next && onZoneChange({ style: next })}
            >
              {ZONE_STYLE_OPTIONS.map((opt) => (
                <ToggleButton key={opt.value} value={opt.value}>
                  <Tooltip title={t(opt.labelKey)}>
                    <Box component="span" display="flex">
                      <Iconify icon={opt.icon} />
                    </Box>
                  </Tooltip>
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          </Stack>
        )}

        {tool === 'freehand' && (
          <Stack direction="row" spacing={0.5} alignItems="center">
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_color')}
            </Typography>
            <HsvColorPicker value={freehandColor} onChange={onFreehandColorChange} />
          </Stack>
        )}
      </Stack>
    </Stack>
  );
}
