import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Popover from '@mui/material/Popover';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { formationNames, FORMATION_FORMATS } from './formations';

// ----------------------------------------------------------------------

const TEAMS = ['player_own', 'player_rival'];

// `format`: that of the pitch, to open with its formations.
export function FormationPicker({ format: pitchFormat, onChoose }) {
  const { t } = useTranslation();
  const [anchor, setAnchor] = useState(null);
  const [team, setTeam] = useState(TEAMS[0]);
  const [chosen, setChosen] = useState(null);
  const usual = pitchFormat === 'futsal' ? 'f5' : pitchFormat || 'f11';
  const format = chosen || usual;

  return (
    <>
      <Button
        size="small"
        variant="soft"
        color="inherit"
        startIcon={<Iconify icon="mdi:account-group" />}
        onClick={(event) => setAnchor(event.currentTarget)}
      >
        {t('label_formation')}
      </Button>
      <Popover
        open={!!anchor}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
      >
        <Stack spacing={2} sx={{ p: 2, width: 280 }}>
          <ToggleButtonGroup
            exclusive
            fullWidth
            size="small"
            value={team}
            onChange={(_, next) => next && setTeam(next)}
          >
            {TEAMS.map((type) => (
              <ToggleButton key={type} value={type}>
                {t(`board_team_${type}`)}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          <TextField
            select
            size="small"
            label={t('board_format')}
            value={format}
            onChange={(event) => setChosen(event.target.value)}
          >
            {FORMATION_FORMATS.map((option) => (
              <MenuItem key={option} value={option}>
                {t(`board_format_${option}`)}
              </MenuItem>
            ))}
          </TextField>
          <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            {formationNames(format).map((name) => (
              <Chip
                key={name}
                label={name}
                variant="soft"
                onClick={() => {
                  setAnchor(null);
                  onChoose({ format, name, team });
                }}
              />
            ))}
          </Stack>
        </Stack>
      </Popover>
    </>
  );
}
