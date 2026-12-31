import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import Autocomplete from '@mui/material/Autocomplete';
import ToggleButton from '@mui/material/ToggleButton';

import { useGetUsers } from 'src/actions/user';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Iconify } from 'src/components/iconify';

import { HsvColorPicker } from '../hsv-color-picker';
import { TOOL_CONFIG, DEFAULT_MARKER_COLOR } from './config';

// ----------------------------------------------------------------------

const firstNames = (name) => name.trim().split(/\s+/).slice(0, 2).join(' ');

// Number, name, position and colours of the selected player. The name can be typed or chosen from the category.
export function PlayerFields({ token, onChange }) {
  const { t } = useTranslation();
  const { selectedWorkspace } = useWorkspace();
  const { users } = useGetUsers(selectedWorkspace);
  const names = [...new Set(users.map((user) => user.name).filter(Boolean))].sort((a, b) => a.localeCompare(b));

  const color = (label, field, fallback, clearLabel) => (
    <Stack direction="row" spacing={0.5} alignItems="center">
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {t(label)}
      </Typography>
      <HsvColorPicker value={token[field] || fallback} onChange={(value) => onChange({ [field]: value })} />
      {token[field] && (
        <Tooltip title={t(clearLabel)}>
          <IconButton size="small" onClick={() => onChange({ [field]: null })}>
            <Iconify icon="solar:close-circle-bold" />
          </IconButton>
        </Tooltip>
      )}
    </Stack>
  );

  return (
    <>
      <TextField
        size="small"
        label={t('label_jersey_number')}
        value={token.label || ''}
        onChange={(event) => onChange({ label: event.target.value.slice(0, 3) })}
        sx={{ width: 90 }}
      />
      <Autocomplete
        freeSolo
        size="small"
        options={names}
        inputValue={token.name || ''}
        onInputChange={(_, value, reason) => {
          if (reason === 'input' || reason === 'clear') onChange({ name: value.slice(0, 30) });
        }}
        onChange={(_, value) => value && onChange({ name: firstNames(value).slice(0, 30) })}
        renderInput={(params) => <TextField {...params} label={t('label_name')} />}
        sx={{ width: 190 }}
      />
      <TextField
        size="small"
        label={t('label_position')}
        value={token.position || ''}
        onChange={(event) => onChange({ position: event.target.value.slice(0, 5) })}
        sx={{ width: 90 }}
      />
      <Tooltip title={t('board_shadow')}>
        <ToggleButton
          size="small"
          value="shadow"
          selected={!!token.shadow}
          onChange={() => onChange({ shadow: !token.shadow })}
          aria-label={t('board_shadow')}
        >
          <Iconify icon="mdi:angle-acute" />
        </ToggleButton>
      </Tooltip>
      {color('label_color', 'color', TOOL_CONFIG[token.type].color, 'board_color_reset')}
      {color('label_bib_color', 'bibColor', DEFAULT_MARKER_COLOR, 'label_remove_bib')}
    </>
  );
}
