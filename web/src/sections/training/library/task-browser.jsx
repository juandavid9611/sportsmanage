import { useInView } from 'framer-motion';
import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState } from 'react';

import Tab from '@mui/material/Tab';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';
import InputAdornment from '@mui/material/InputAdornment';

import { useGetTask, setFavoriteTask } from 'src/actions/training-tasks';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';

import { DrawingPreview } from './drawing-preview';
import {
  KINDS,
  SPACES,
  MOMENTS,
  PHYSICAL,
  DURATIONS,
  AGE_GROUPS,
  filterTasks,
  playersLabel,
  EMPTY_FILTERS,
} from './library';

// ----------------------------------------------------------------------

const TABS = [
  { value: 'mine', test: (task, { userId }) => task.share !== 'template' && task.createdBy === userId },
  { value: 'club', test: (task) => task.share === 'club' },
  { value: 'template', test: (task) => task.share === 'template' },
  { value: 'favorite', test: (task) => task.favorite },
  { value: 'proposed', reviewer: true, test: (task) => task.share === 'proposed' },
];

export function TaskLabels({ task }) {
  const { t } = useTranslation();
  return (
    <>
      {task.kind && <Label>{t(`task_kind_${task.kind}`)}</Label>}
      {task.moment && task.moment !== task.kind && <Label color="info">{t(`task_moment_${task.moment}`)}</Label>}
      {task.physical && <Label color="success">{t(`training_orientation_${task.physical}`)}</Label>}
      {task.share === 'template' && !task.validated && <Label color="warning">{t('task_pending')}</Label>}
      {task.share === 'proposed' && <Label color="warning">{t('task_proposed')}</Label>}
    </>
  );
}

export function TaskFacts({ task }) {
  const { t } = useTranslation();
  const facts = [
    task.durationMinutes > 0 && ['solar:clock-circle-bold', `${task.durationMinutes} min`],
    playersLabel(task) && ['solar:users-group-rounded-bold', playersLabel(task)],
    task.length && task.width && ['mdi:ruler-square', t('board_size', { length: task.length, width: task.width })],
  ].filter(Boolean);
  return (
    <Stack direction="row" useFlexGap spacing={1.5} sx={{ flexWrap: 'wrap', color: 'text.secondary' }}>
      {facts.map(([icon, text]) => (
        <Stack key={icon} direction="row" spacing={0.5} alignItems="center">
          <Iconify icon={icon} width={16} />
          <Typography variant="caption">{text}</Typography>
        </Stack>
      ))}
    </Stack>
  );
}

export function FavoriteButton({ task, workspaceId, sx }) {
  const { t } = useTranslation();
  const label = t(task.favorite ? 'task_favorite_remove' : 'task_favorite_add');
  const handleClick = async () => {
    try {
      await setFavoriteTask(task.id, !task.favorite, workspaceId);
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    }
  };
  return (
    <Tooltip title={label}>
      <IconButton aria-label={label} color={task.favorite ? 'warning' : 'default'} onClick={handleClick} sx={sx}>
        <Iconify icon={task.favorite ? 'solar:star-bold' : 'solar:star-outline'} />
      </IconButton>
    </Tooltip>
  );
}

function TaskCard({ task, workspaceId, onOpen }) {
  const ref = useRef(null);
  // The list comes without drawings (only the templates have theirs): each one is asked for when its card is seen.
  const seen = useInView(ref, { once: true, margin: '200px' });
  const missing = seen && task.hasDiagram && !task.diagram;
  const { task: complete } = useGetTask(workspaceId, missing ? task.id : null);
  const diagram = task.diagram || (task.hasDiagram && complete?.diagram);
  return (
    <Card ref={ref} sx={{ display: 'flex' }}>
      <CardActionArea
        component="div"
        onClick={() => onOpen(task)}
        sx={{ display: 'flex', flexDirection: 'column', alignItems: 'stretch', justifyContent: 'flex-start' }}
      >
        <Box
          sx={{
            p: 1.5,
            height: 170,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'text.disabled',
            bgcolor: 'background.neutral',
            pointerEvents: 'none',
          }}
        >
          {diagram ? (
            <DrawingPreview diagram={diagram} height={146} />
          ) : (
            <Iconify icon={task.hasDiagram ? 'mdi:soccer-field' : 'solar:document-text-bold'} width={48} />
          )}
        </Box>
        <Stack spacing={1} sx={{ p: 2 }}>
          <Typography variant="subtitle1" sx={{ pr: 4 }}>
            {task.name}
          </Typography>
          {task.principle && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {task.principle}
            </Typography>
          )}
          <Stack direction="row" useFlexGap spacing={0.75} sx={{ flexWrap: 'wrap' }}>
            <TaskLabels task={task} />
          </Stack>
          <TaskFacts task={task} />
        </Stack>
      </CardActionArea>
      <FavoriteButton task={task} workspaceId={workspaceId} sx={{ position: 'absolute', top: 178, right: 8 }} />
    </Card>
  );
}

// ----------------------------------------------------------------------

// The library as cards, with its tabs and filters. `library`: what useLibrary answers.
export function TaskBrowser({ library, onOpen }) {
  const { t } = useTranslation();
  const { tasks, who, workspaceId, libraryLoading, libraryError } = library;
  const [chosenTab, setChosenTab] = useState(null);
  const [filters, setFilters] = useState(EMPTY_FILTERS);

  const byTab = useMemo(
    () =>
      TABS.filter((tab) => !tab.reviewer || who.reviewer).map((tab) => ({
        ...tab,
        tasks: tasks.filter((task) => tab.test(task, who)),
      })),
    [tasks, who]
  );
  // Until somebody chooses, the first tab that has something.
  const active = byTab.find((tab) => tab.value === chosenTab) || byTab.find((tab) => tab.tasks.length) || byTab[0];
  const found = filterTasks(active.tasks, filters);
  const filtering = Object.values(filters).some(Boolean);

  const setFilter = (name) => (event) => setFilters((prev) => ({ ...prev, [name]: event.target.value }));

  const select = (name, options, label) => (
    <TextField
      select
      size="small"
      label={t(`task_filter_${name}`)}
      value={filters[name]}
      onChange={setFilter(name)}
      InputLabelProps={{ shrink: true }}
      SelectProps={{ displayEmpty: true }}
    >
      <MenuItem value="">{t('label_all')}</MenuItem>
      {options.map((option) => (
        <MenuItem key={option} value={option}>
          {label(option)}
        </MenuItem>
      ))}
    </TextField>
  );

  if (libraryLoading) return <LoadingScreen />;

  return (
    <Stack spacing={3}>
      {libraryError && (
        <Typography variant="body2" sx={{ color: 'error.main' }}>
          {t('task_load_error')}
        </Typography>
      )}

      <Tabs value={active.value} onChange={(_, next) => setChosenTab(next)} variant="scrollable" allowScrollButtonsMobile>
        {byTab.map((tab) => (
          <Tab
            key={tab.value}
            value={tab.value}
            label={t(`task_tab_${tab.value}`)}
            iconPosition="end"
            icon={<Label variant={tab.value === active.value ? 'filled' : 'soft'}>{tab.tasks.length}</Label>}
          />
        ))}
      </Tabs>

      <Stack spacing={1.5}>
        <TextField
          fullWidth
          value={filters.text}
          onChange={setFilter('text')}
          placeholder={t('task_search')}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <Iconify icon="eva:search-fill" sx={{ color: 'text.disabled' }} />
              </InputAdornment>
            ),
          }}
        />
        <Box
          sx={{
            gap: 1.5,
            display: 'grid',
            gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)', lg: 'repeat(7, 1fr)' },
          }}
        >
          {select('moment', MOMENTS, (value) => t(`task_moment_${value}`))}
          {select('kind', KINDS, (value) => t(`task_kind_${value}`))}
          {select('physical', PHYSICAL, (value) => t(`training_orientation_${value}`))}
          {select('ageGroup', AGE_GROUPS, (value) => t(`task_age_${value}`))}
          <TextField
            size="small"
            type="number"
            label={t('task_filter_players')}
            value={filters.players}
            onChange={setFilter('players')}
            InputLabelProps={{ shrink: true }}
            inputProps={{ min: 1, max: 50 }}
          />
          {select('minutes', DURATIONS, (value) => t('task_up_to_minutes', { value }))}
          {select('space', SPACES, (value) => t('task_up_to_meters', { value }))}
        </Box>
        {filtering && (
          <Button
            size="small"
            variant="soft"
            color="inherit"
            onClick={() => setFilters(EMPTY_FILTERS)}
            sx={{ alignSelf: 'flex-start' }}
          >
            {t('task_clear_filters')}
          </Button>
        )}
      </Stack>

      {!found.length && (
        <EmptyContent
          filled
          title={t(filtering ? 'task_empty_filtered' : `task_empty_${active.value}`)}
          sx={{ py: 8 }}
        />
      )}

      <Box
        sx={{
          gap: 3,
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(3, 1fr)' },
        }}
      >
        {found.map((task) => (
          <TaskCard key={task.id} task={task} workspaceId={workspaceId} onOpen={onOpen} />
        ))}
      </Box>
    </Stack>
  );
}
