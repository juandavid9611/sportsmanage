import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Menu from '@mui/material/Menu';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import Checkbox from '@mui/material/Checkbox';
import MenuItem from '@mui/material/MenuItem';
import IconButton from '@mui/material/IconButton';

import { Iconify } from 'src/components/iconify';

import { LAYERS } from './model';

// ----------------------------------------------------------------------

function BoardMenu({ label, icon, children }) {
  const [anchor, setAnchor] = useState(null);
  return (
    <>
      <Button
        size="small"
        variant="soft"
        color="inherit"
        startIcon={<Iconify icon={icon} />}
        onClick={(event) => setAnchor(event.currentTarget)}
      >
        {label}
      </Button>
      <Menu open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)}>
        {children(() => setAnchor(null))}
      </Menu>
    </>
  );
}

const ALIGN_ICONS = {
  left: 'mdi:align-horizontal-left',
  center: 'mdi:align-horizontal-center',
  right: 'mdi:align-horizontal-right',
  top: 'mdi:align-vertical-top',
  middle: 'mdi:align-vertical-center',
  bottom: 'mdi:align-vertical-bottom',
};

// `actions`: what the board can do with the selection. `count`: how many elements are selected.
export function ArrangeMenu({ actions, count, grouped, locked }) {
  const { t } = useTranslation();
  return (
    <BoardMenu label={t('board_arrange')} icon="mdi:shape-outline">
      {(close) => {
        const item = (key, icon, label, onClick, disabled) => (
          <MenuItem
            key={key}
            disabled={disabled}
            onClick={() => {
              close();
              onClick();
            }}
          >
            <Iconify icon={icon} />
            {label}
          </MenuItem>
        );
        return [
          item('duplicate', 'mdi:content-duplicate', t('label_duplicate_selected'), actions.duplicate, !count),
          item('copy', 'mdi:content-copy', t('board_copy'), actions.copy, !count),
          item('paste', 'mdi:content-paste', t('board_paste'), actions.paste),
          <Divider key="d1" />,
          item('front', 'mdi:flip-to-front', t('label_bring_to_front'), () => actions.reorder(true), count !== 1),
          item('back', 'mdi:flip-to-back', t('label_send_to_back'), () => actions.reorder(false), count !== 1),
          grouped
            ? item('ungroup', 'mdi:ungroup', t('board_ungroup'), actions.ungroup)
            : item('group', 'mdi:group', t('board_group'), actions.group, count < 2),
          item('lock', 'mdi:lock-outline', t('board_lock'), actions.lock, !count),
          item(
            'unlock',
            'mdi:lock-open-outline',
            t('board_unlock_all', { total: locked }),
            actions.unlock,
            !locked
          ),
          <Divider key="d2" />,
          ...Object.entries(ALIGN_ICONS).map(([edge, icon]) =>
            item(edge, icon, t(`board_align_${edge}`), () => actions.align(edge), count < 2)
          ),
          item('dx', 'mdi:distribute-horizontal-center', t('board_distribute_x'), () => actions.distribute('x'), count < 3),
          item('dy', 'mdi:distribute-vertical-center', t('board_distribute_y'), () => actions.distribute('y'), count < 3),
        ];
      }}
    </BoardMenu>
  );
}

export function ViewMenu({ settings, onChange }) {
  const { t } = useTranslation();
  const { hidden, snap } = settings;
  const toggle = (key) =>
    onChange({ hidden: hidden.includes(key) ? hidden.filter((item) => item !== key) : [...hidden, key] });

  return (
    <BoardMenu label={t('board_view')} icon="mdi:layers-outline">
      {() => [
        <MenuItem key="snap" onClick={() => onChange({ snap: !snap })}>
          <Checkbox size="small" disableRipple checked={snap} sx={{ p: 0, mr: 1 }} />
          {t('board_snap')}
        </MenuItem>,
        <Divider key="line" />,
        ...LAYERS.map((key) => (
          <MenuItem key={key} onClick={() => toggle(key)}>
            <Checkbox size="small" disableRipple checked={!hidden.includes(key)} sx={{ p: 0, mr: 1 }} />
            {t(`board_layer_${key}`)}
          </MenuItem>
        )),
      ]}
    </BoardMenu>
  );
}

export function ZoomButtons({ zoom, onZoom, onWhole }) {
  const { t } = useTranslation();
  const button = (label, icon, onClick, disabled) => (
    <Tooltip title={t(label)}>
      <span>
        <IconButton size="small" aria-label={t(label)} disabled={disabled} onClick={onClick}>
          <Iconify icon={icon} />
        </IconButton>
      </span>
    </Tooltip>
  );
  return (
    <>
      {button('board_zoom_out', 'mdi:magnify-minus-outline', () => onZoom(1 / 1.5), zoom <= 1)}
      {button('board_zoom_in', 'mdi:magnify-plus-outline', () => onZoom(1.5), zoom >= 4)}
      {zoom > 1 && button('board_zoom_whole', 'mdi:fit-to-screen-outline', onWhole)}
    </>
  );
}
