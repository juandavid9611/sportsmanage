import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Popover from '@mui/material/Popover';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { HsvColorPicker } from '../hsv-color-picker';
import {
  CATEGORIES,
  FORMATIONS,
  TOOL_CONFIG,
  PLAYER_TYPES,
  ZONE_STYLE_OPTIONS,
  DEFAULT_MARKER_COLOR,
} from './config';

// ----------------------------------------------------------------------

export function BoardToolbar({
  tool,
  onToolChange,
  pitchMode,
  onPitchModeChange,
  canUndo,
  onUndo,
  canRedo,
  onRedo,
  hasSelection,
  canReorder,
  selectedCount,
  onDuplicate,
  onReorder,
  onDelete,
  onClear,
  onExportImage,
  onFormation,
  selectedToken,
  onTokenChange,
  selectedZone,
  onZoneChange,
  freehandColor,
  onFreehandColorChange,
}) {
  const { t } = useTranslation();
  const [activeCategory, setActiveCategory] = useState('players');
  const [formationAnchor, setFormationAnchor] = useState(null);
  const activeCategoryDef = CATEGORIES.find((cat) => cat.key === activeCategory) || CATEGORIES[0];

  return (
    <Stack spacing={1}>
      <Stack direction="row" flexWrap="wrap" gap={1} alignItems="center">
        <ToggleButtonGroup exclusive size="small" value={tool} onChange={onToolChange}>
          <ToggleButton value="select">
            <Tooltip title={t('label_select_move')}>
              <Box component="span" display="flex">
                <Iconify icon="mdi:cursor-move" />
              </Box>
            </Tooltip>
          </ToggleButton>
        </ToggleButtonGroup>

        <Tabs
          value={activeCategory}
          onChange={(_, next) => setActiveCategory(next)}
          sx={{ minHeight: 32 }}
        >
          {CATEGORIES.map((cat) => (
            <Tab
              key={cat.key}
              value={cat.key}
              label={t(cat.labelKey)}
              sx={{ minHeight: 32, py: 0, minWidth: 'auto', px: 1.5 }}
            />
          ))}
        </Tabs>

        <ToggleButtonGroup
          exclusive
          size="small"
          value={pitchMode}
          onChange={(_, next) => next && onPitchModeChange(next)}
        >
          <ToggleButton value="half">{t('label_half_pitch')}</ToggleButton>
          <ToggleButton value="full">{t('label_full_pitch')}</ToggleButton>
        </ToggleButtonGroup>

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

        <Tooltip title={t('label_duplicate_selected')}>
          <span>
            <IconButton
              size="small"
              disabled={!hasSelection}
              onClick={onDuplicate}
            >
              <Iconify icon="mdi:content-duplicate" />
            </IconButton>
          </span>
        </Tooltip>

        <Tooltip title={t('label_bring_to_front')}>
          <span>
            <IconButton size="small" disabled={!canReorder} onClick={() => onReorder(true)}>
              <Iconify icon="mdi:flip-to-front" />
            </IconButton>
          </span>
        </Tooltip>

        <Tooltip title={t('label_send_to_back')}>
          <span>
            <IconButton size="small" disabled={!canReorder} onClick={() => onReorder(false)}>
              <Iconify icon="mdi:flip-to-back" />
            </IconButton>
          </span>
        </Tooltip>

        <Tooltip title={t('label_delete_selected')}>
          <span>
            <IconButton
              size="small"
              disabled={!hasSelection}
              onClick={onDelete}
            >
              <Iconify icon="solar:trash-bin-trash-bold" />
            </IconButton>
          </span>
        </Tooltip>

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

        {selectedCount > 0 && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {`${selectedCount} ${t('label_selected_count')}`}
          </Typography>
        )}
      </Stack>

      <Stack direction="row" flexWrap="wrap" gap={1} alignItems="center">
        <ToggleButtonGroup exclusive size="small" value={tool} onChange={onToolChange}>
          {activeCategoryDef.tools.map((toolKey) => {
            const cfg = TOOL_CONFIG[toolKey];
            return (
              <ToggleButton key={toolKey} value={toolKey}>
                <Tooltip title={t(cfg.labelKey)}>
                  <Box component="span" display="flex" sx={{ color: cfg.color }}>
                    <Iconify icon={cfg.icon} />
                  </Box>
                </Tooltip>
              </ToggleButton>
            );
          })}
        </ToggleButtonGroup>

        {activeCategory === 'players' && (
          <>
            <Button
              size="small"
              variant="outlined"
              startIcon={<Iconify icon="mdi:account-group" />}
              onClick={(evt) => setFormationAnchor(evt.currentTarget)}
            >
              {t('label_formation')}
            </Button>
            <Popover
              open={!!formationAnchor}
              anchorEl={formationAnchor}
              onClose={() => setFormationAnchor(null)}
            >
              <Stack sx={{ p: 1, minWidth: 140 }}>
                {Object.keys(FORMATIONS).map((key) => (
                  <Button
                    key={key}
                    size="small"
                    onClick={() => {
                          setFormationAnchor(null);
                          onFormation(key);
                        }}
                    sx={{ justifyContent: 'flex-start' }}
                  >
                    {key}
                  </Button>
                ))}
              </Stack>
            </Popover>
          </>
        )}

        {selectedToken && PLAYER_TYPES.includes(selectedToken.type) && (
          <>
            <TextField
              size="small"
              label={t('label_jersey_number')}
              value={selectedToken.label}
              onChange={(evt) =>
                onTokenChange({ label: evt.target.value.slice(0, 3) })
              }
              sx={{ width: 110 }}
            />
            <Stack direction="row" spacing={0.5} alignItems="center">
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('label_bib_color')}
              </Typography>
              <HsvColorPicker
                value={selectedToken.bibColor || DEFAULT_MARKER_COLOR}
                onChange={(color) => onTokenChange({ bibColor: color })}
              />
              {selectedToken.bibColor && (
                <Tooltip title={t('label_remove_bib')}>
                  <IconButton
                    size="small"
                    onClick={() => onTokenChange({ bibColor: null })}
                  >
                    <Iconify icon="solar:close-circle-bold" />
                  </IconButton>
                </Tooltip>
              )}
            </Stack>
          </>
        )}

        {selectedToken?.type === 'marker' && (
          <Stack direction="row" spacing={0.5} alignItems="center">
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_color')}
            </Typography>
            <HsvColorPicker
              value={selectedToken.color || DEFAULT_MARKER_COLOR}
              onChange={(color) => onTokenChange({ color })}
            />
          </Stack>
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
