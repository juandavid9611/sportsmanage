import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { ArrowFields } from './arrow-fields';
import { PlayerFields } from './player-fields';
import { FormationPicker } from './formation-picker';
import { HsvColorPicker } from '../hsv-color-picker';
import {
  CATEGORIES,
  TOOL_CONFIG,
  PLAYER_TYPES,
  ZONE_STYLE_OPTIONS,
} from './config';

// ----------------------------------------------------------------------

const COLORED_MATERIAL = ['marker', 'plate', 'bibs', 'text'];

export function BoardToolbar({
  tool,
  onToolChange,
  pitchControl,
  menus,
  formationFormat,
  canUndo,
  onUndo,
  canRedo,
  onRedo,
  hasSelection,
  selectedCount,
  onDelete,
  onClear,
  onExportImage,
  onFormation,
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
  const [activeCategory, setActiveCategory] = useState('players');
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
          variant="scrollable"
          allowScrollButtonsMobile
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
                  <Box component="span" display="flex" sx={{ color: toolKey === 'text' ? 'text.primary' : cfg.color }}>
                    <Iconify icon={cfg.icon} />
                  </Box>
                </Tooltip>
              </ToggleButton>
            );
          })}
        </ToggleButtonGroup>

        {tool === 'arrow_link' && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {t('board_link_hint')}
          </Typography>
        )}

        {activeCategory === 'players' && <FormationPicker format={formationFormat} onChoose={onFormation} />}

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
