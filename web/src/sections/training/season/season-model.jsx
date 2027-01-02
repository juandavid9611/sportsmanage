import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import Autocomplete from '@mui/material/Autocomplete';

import { uuidv4 } from 'src/utils/uuidv4';
import { fDate } from 'src/utils/format-time';

import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';

import { DayField } from './day-field';
import { gameModels } from './game-models';
import { noon, MOMENTS, DIMENSIONS } from './season-options';
import { formationNames, FORMATION_FORMATS } from '../board/formations';

// ----------------------------------------------------------------------

const SYSTEMS = [...new Set(FORMATION_FORMATS.flatMap(formationNames))];

// Step 2: how the team wants to play and what it wants to achieve.
export function SeasonModel({ form, onChange }) {
  const { t, i18n } = useTranslation();
  const [replacing, setReplacing] = useState(null);

  const written =
    Object.values(form.principles).some((text) => text.trim()) ||
    form.objectives.some((item) => item.text.trim());

  const applyModel = (model) => {
    onChange({
      system: model.system,
      principles: model.principles,
      objectives: model.objectives.map(([dimension, text, indicator, target]) => ({
        id: uuidv4(),
        dimension,
        text,
        indicator,
        target,
      })),
    });
    setReplacing(null);
  };

  const setObjective = (id, changes) =>
    onChange({
      objectives: form.objectives.map((item) => (item.id === id ? { ...item, ...changes } : item)),
    });

  const system = (name, label) => (
    <Autocomplete
      freeSolo
      options={SYSTEMS}
      inputValue={form[name]}
      value={form[name] || null}
      onInputChange={(_, value) => value !== form[name] && onChange({ [name]: value.slice(0, 40) })}
      renderInput={(params) => <TextField {...params} size="small" label={t(label)} />}
    />
  );

  return (
    <Stack spacing={4}>
      <Stack spacing={2}>
        <Typography variant="subtitle1">{t('season_model')}</Typography>
        <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t('season_model_start')}
          </Typography>
          {gameModels(i18n.resolvedLanguage || i18n.language).map((model) => (
            <Chip
              key={model.id}
              label={model.name}
              variant="outlined"
              onClick={() => (written ? setReplacing(model) : applyModel(model))}
            />
          ))}
        </Stack>
        <Box
          sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' } }}
        >
          {system('system', 'season_system')}
          {system('alternateSystem', 'season_alternate_system')}
          {MOMENTS.map((moment) => (
            <TextField
              key={moment}
              multiline
              minRows={2}
              size="small"
              label={t(`season_moment_${moment}`)}
              value={form.principles[moment]}
              onChange={(event) =>
                onChange({ principles: { ...form.principles, [moment]: event.target.value } })
              }
              inputProps={{ maxLength: 2000 }}
            />
          ))}
        </Box>
      </Stack>

      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="subtitle1">{t('season_objectives')}</Typography>
        {form.objectives.map((item) => (
          <Box
            key={item.id}
            sx={{
              p: 2,
              gap: 1.5,
              width: 1,
              display: 'grid',
              borderRadius: 1.5,
              alignItems: 'start',
              bgcolor: (theme) => theme.palette.background.neutral,
              gridTemplateColumns: { xs: '1fr auto', md: '130px 1.6fr 1.3fr 1.3fr auto' },
              '& > .full': { gridColumn: { xs: '1 / -1', md: 'auto' } },
            }}
          >
            <TextField
              select
              size="small"
              label={t('season_dimension')}
              value={item.dimension}
              onChange={(event) => setObjective(item.id, { dimension: event.target.value })}
            >
              {DIMENSIONS.map((dimension) => (
                <MenuItem key={dimension} value={dimension}>
                  {t(`season_dimension_${dimension}`)}
                </MenuItem>
              ))}
            </TextField>
            {[
              ['text', 'season_objective', 500],
              ['indicator', 'season_indicator', 300],
              ['target', 'season_target', 300],
            ].map(([name, label, maxLength]) => (
              <TextField
                key={name}
                multiline
                size="small"
                className="full"
                label={t(label)}
                placeholder={t(`${label}_example`)}
                InputLabelProps={{ shrink: true }}
                value={item[name]}
                onChange={(event) => setObjective(item.id, { [name]: event.target.value })}
                inputProps={{ maxLength }}
                sx={{ order: { xs: 1, md: 0 } }}
              />
            ))}
            <IconButton
              color="error"
              aria-label={t('season_remove_objective')}
              onClick={() =>
                onChange({ objectives: form.objectives.filter((other) => other !== item) })
              }
            >
              <Iconify icon="solar:trash-bin-trash-bold" />
            </IconButton>
          </Box>
        ))}
        <Button
          size="small"
          variant="soft"
          disabled={form.objectives.length >= 30}
          startIcon={<Iconify icon="mingcute:add-line" />}
          onClick={() =>
            onChange({
              objectives: [
                ...form.objectives,
                {
                  id: uuidv4(),
                  // The first dimension that has none yet.
                  dimension:
                    DIMENSIONS.find(
                      (name) => !form.objectives.some((item) => item.dimension === name)
                    ) || 'tactical',
                  text: '',
                  indicator: '',
                  target: '',
                },
              ],
            })
          }
        >
          {t('season_add_objective')}
        </Button>
      </Stack>

      <Stack spacing={2}>
        <Typography variant="subtitle1">{t('season_start_point')}</Typography>
        <TextField
          multiline
          minRows={3}
          label={t('season_diagnosis')}
          helperText={t('season_diagnosis_hint')}
          value={form.diagnosis}
          onChange={(event) => onChange({ diagnosis: event.target.value })}
          inputProps={{ maxLength: 3000 }}
        />
        <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
          <DayField
            // Empty again after each date.
            key={form.evaluationDates.length}
            label={t('season_add_evaluation')}
            min={form.startDate}
            max={form.endDate}
            disabled={form.evaluationDates.length >= 12}
            onChange={(day) =>
              onChange({ evaluationDates: [...new Set([...form.evaluationDates, day])].sort() })
            }
            sx={{ width: 230 }}
          />
          {form.evaluationDates.map((day) => (
            <Chip
              key={day}
              label={fDate(noon(day), 'D MMM YYYY')}
              onDelete={() =>
                onChange({ evaluationDates: form.evaluationDates.filter((other) => other !== day) })
              }
            />
          ))}
        </Stack>
      </Stack>

      <ConfirmDialog
        open={!!replacing}
        onClose={() => setReplacing(null)}
        title={replacing?.name}
        content={t('season_model_replace')}
        action={
          <Button variant="contained" onClick={() => applyModel(replacing)}>
            {t('season_replace')}
          </Button>
        }
      />
    </Stack>
  );
}
