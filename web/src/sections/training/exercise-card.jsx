import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Tooltip from '@mui/material/Tooltip';
import Collapse from '@mui/material/Collapse';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import InputAdornment from '@mui/material/InputAdornment';

import { useBoolean } from 'src/hooks/use-boolean';

import { CONTENTS } from 'src/utils/training-overview';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { MOMENTS } from './library/library';
import { SequenceBoard } from './sequence-board';
import { contentLabel } from './overview/content-bars';

// ----------------------------------------------------------------------

export function ExerciseCard({
  exercise,
  index,
  authorId,
  readOnly = false,
  defaultExpanded = true,
  onChange,
  onRemove,
  onDuplicate,
  onSaveToLibrary,
}) {
  const { t } = useTranslation();
  const expanded = useBoolean(defaultExpanded);

  const choose = (name, label, options, textOf) => (
    <TextField
      select
      size="small"
      label={t(label)}
      value={exercise[name] || ''}
      onChange={(evt) => {
        const value = evt.target.value || null;
        const isSetPiece = name === 'content' && value === 'set_pieces' && !exercise.moment;
        onChange({ ...exercise, [name]: value, ...(isSetPiece && { moment: 'set_piece' }) });
      }}
      InputLabelProps={{ shrink: true }}
      SelectProps={{ displayEmpty: true }}
    >
      <MenuItem value="">{t('training_exercise_not_said')}</MenuItem>
      {options.map((option) => (
        <MenuItem key={option} value={option}>
          {t(textOf(option))}
        </MenuItem>
      ))}
    </TextField>
  );
  const momentLabel = (moment) => `task_moment_${moment}`;

  const handleField = (field) => (evt) => onChange({ ...exercise, [field]: evt.target.value });

  return (
    <Card
      sx={{
        p: 2,
        borderRadius: 2.5,
        // Every card starts its own stacking level, which would leave the full-screen board under the side menu.
        '&:has([data-board-expanded])': { zIndex: 'auto', overflow: 'visible' },
      }}
    >
      <Stack direction="row" alignItems="center" spacing={1.5} sx={{ mb: expanded.value ? 2 : 0 }}>
        <Avatar
          sx={{
            width: 30,
            height: 30,
            fontSize: 13,
            fontWeight: 800,
            flexShrink: 0,
            bgcolor: readOnly ? 'text.disabled' : 'primary.main',
          }}
        >
          {index + 1}
        </Avatar>

        {!readOnly ? (
          <TextField
            size="small"
            placeholder={t('label_exercise_name')}
            value={exercise.name || ''}
            onChange={handleField('name')}
            sx={{ flexGrow: 1 }}
          />
        ) : (
          <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
            {exercise.name}
          </Typography>
        )}

        <TextField
          size="small"
          type="number"
          disabled={readOnly}
          label={t('label_duration_minutes')}
          value={exercise.durationMinutes || ''}
          onChange={handleField('durationMinutes')}
          sx={{
            width: 150,
            '& .MuiOutlinedInput-root': { borderRadius: 999 },
          }}
          inputProps={{ min: 0 }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <Iconify icon="solar:clock-circle-bold" width={16} sx={{ color: 'text.disabled' }} />
              </InputAdornment>
            ),
          }}
        />

        <Tooltip title={t(expanded.value ? 'label_collapse_exercise' : 'label_expand_exercise')}>
          <IconButton onClick={expanded.onToggle}>
            <Iconify icon={expanded.value ? 'eva:arrow-ios-downward-fill' : 'eva:arrow-ios-forward-fill'} />
          </IconButton>
        </Tooltip>

        {!readOnly && onSaveToLibrary && (
          <Tooltip title={t(exercise.name?.trim() ? 'task_save_exercise' : 'task_save_exercise_name')}>
            <span>
              <IconButton
                aria-label={t('task_save_exercise')}
                disabled={!exercise.name?.trim()}
                onClick={onSaveToLibrary}
              >
                <Iconify icon="solar:notes-bold" />
              </IconButton>
            </span>
          </Tooltip>
        )}

        {!readOnly && onDuplicate && (
          <Tooltip title={t('label_duplicate_exercise')}>
            <IconButton onClick={onDuplicate}>
              <Iconify icon="mdi:content-duplicate" />
            </IconButton>
          </Tooltip>
        )}

        {!readOnly && (
          <Tooltip title={t('label_delete_exercise')}>
            <IconButton color="error" onClick={onRemove}>
              <Iconify icon="solar:trash-bin-trash-bold" />
            </IconButton>
          </Tooltip>
        )}
      </Stack>

      <Collapse in={expanded.value}>
        <Stack spacing={2}>
          {!readOnly && (
            <Box sx={{ gap: 2, display: 'grid', maxWidth: 560, gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
              {choose('content', 'training_exercise_content', CONTENTS, contentLabel)}
              {choose('moment', 'task_filter_moment', MOMENTS, momentLabel)}
            </Box>
          )}
          {readOnly && (exercise.content || exercise.moment) && (
            <Stack direction="row" spacing={1}>
              {exercise.content && <Label>{t(contentLabel(exercise.content))}</Label>}
              {exercise.moment && <Label color="info">{t(momentLabel(exercise.moment))}</Label>}
            </Stack>
          )}
          <TextField
            fullWidth
            multiline
            rows={2}
            disabled={readOnly}
            label={t('label_instructions')}
            value={exercise.instructions || ''}
            onChange={handleField('instructions')}
          />

          <SequenceBoard
            authorId={authorId}
            value={exercise.diagram}
            readOnly={readOnly}
            fileName={exercise.name || t('label_exercise')}
            onChange={(diagram) => onChange({ ...exercise, diagram })}
          />
        </Stack>
      </Collapse>
    </Card>
  );
}
