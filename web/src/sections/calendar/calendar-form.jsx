import { z as zod } from 'zod';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm, Controller } from 'react-hook-form';
import { useMemo, useState, useCallback } from 'react';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogActions from '@mui/material/DialogActions';
import { Switch, MenuItem, FormControlLabel } from '@mui/material';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fIsAfter, fTimestamp } from 'src/utils/format-time';
import { toEventBody, isMatchCategory } from 'src/utils/club-event-view';

import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetEngagementTournaments } from 'src/actions/engagement';
import {
  createClubEvent,
  updateClubEvent,
  deleteClubEvent,
  participateClubEvent,
} from 'src/actions/club-events';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { Form, Field } from 'src/components/hook-form';
import { ColorPicker } from 'src/components/color-utils';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

export function getEventSchema(t) {
  return zod.object({
    title: zod
      .string()
      .min(1, { message: t('title_required') })
      .max(100, { message: t('label_title_max_100') }),
    location: zod.string().max(100, { message: t('label_location_max_100') }),
    description: zod.string().max(300, { message: t('label_description_max_300') }),
    // Not required
    color: zod.string(),
    allDay: zod.boolean(),
    start: zod.union([zod.string(), zod.number()]),
    end: zod.union([zod.string(), zod.number()]),
    category: zod.string().min(1, { message: t('category_required') }),
    group: zod.string().min(1, { message: t('group_required') }),
  });
}

// ----------------------------------------------------------------------

export function CalendarForm({ currentEvent, colorOptions, onClose }) {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { workspaceRole, selectedWorkspace } = useWorkspace();
  const router = useRouter();
  const isAdminOrCoach = workspaceRole === 'admin' || workspaceRole === 'coach';
  const [isParticipating, setIsParticipating] = useState(
    (currentEvent?.participants && user?.id in currentEvent.participants) || false
  );
  const EventSchema = useMemo(() => getEventSchema(t), [t]);

  // A match IS an event: its competition is a field of the event (`competition_id`).
  const { tournaments } = useGetEngagementTournaments(selectedWorkspace?.id);
  const [torneoId, setTorneoId] = useState(currentEvent?.competitionId || '');

  const methods = useForm({
    mode: 'all',
    resolver: zodResolver(EventSchema),
    defaultValues: currentEvent,
  });

  const {
    reset,
    watch,
    control,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const values = watch();

  const dateError = fIsAfter(values.start, values.end);

  const onSubmit = handleSubmit(async (data) => {
    if (dateError) return;

    const body = toEventBody(
      {
        ...data,
        start: fTimestamp(data?.start),
        end: fTimestamp(data?.end),
        competitionId: isAdminOrCoach && isMatchCategory(data?.category) ? torneoId : '',
      },
      currentEvent?.id ? currentEvent : undefined
    );

    try {
      if (currentEvent?.id) {
        await updateClubEvent(currentEvent.id, body, selectedWorkspace?.id);
        toast.success(t('update_success'));
      } else {
        await createClubEvent(body, selectedWorkspace?.id);
        toast.success(t('create_success'));
      }
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_event_save_error'));
      return;
    }

    onClose();
    reset();
  });

  const handleChangeIsParticipating = useCallback(
    async (event) => {
      const { checked } = event.target;
      try {
        setIsParticipating(checked);
        await participateClubEvent(`${currentEvent?.id}`, checked, selectedWorkspace?.id, user);
        toast.success(t('label_participate_success'));
        // Whether this shows up as "called up" on the match's lineup is
        // derived live from this event's bookers (see MatchesPanel /
        // LineupForm) — no local copy to keep in sync.
      } catch (error) {
        setIsParticipating(!checked);
        console.error(error);
      }
    },
    [currentEvent?.id, setIsParticipating, selectedWorkspace?.id, t, user]
  );

  const onDelete = useCallback(async () => {
    try {
      await deleteClubEvent(`${currentEvent?.id}`, selectedWorkspace?.id);
      toast.success(t('delete_success'));
      onClose();
    } catch (error) {
      console.error(error);
    }
  }, [currentEvent?.id, onClose, selectedWorkspace?.id, t]);

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Scrollbar sx={{ p: 3, bgcolor: 'background.neutral' }}>
        <Stack spacing={3}>
          <Field.Text name="title" label={t('title')} disabled={!isAdminOrCoach} />

          <Field.Text name="location" label={t('label_location')} disabled={!isAdminOrCoach} />

          <Field.Text
            name="description"
            label={t('label_description')}
            multiline
            rows={2}
            disabled={!isAdminOrCoach}
          />

          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
            <Field.Select
              name="category"
              label={t('category')}
              InputLabelProps={{ shrink: true }}
              disabled={!isAdminOrCoach}
            >
              {['match', 'training', 'other'].map((option) => (
                <MenuItem key={option} value={option} sx={{ textTransform: 'capitalize' }}>
                  {t(option)}
                </MenuItem>
              ))}
            </Field.Select>
            {currentEvent?.id && (
              <FormControlLabel
                disabled={values.category === 'other'}
                control={
                  <Switch checked={isParticipating} onChange={handleChangeIsParticipating} />
                }
                label={t('label_sign_up')}
              />
            )}
          </Stack>

          {values.category === 'match' && (
            <TextField
              select
              label={t('label_tournament_optional')}
              value={torneoId}
              onChange={(e) => setTorneoId(e.target.value)}
              disabled={!isAdminOrCoach}
              helperText={t('label_tournament_help')}
            >
              <MenuItem value="">{t('label_tournament_none')}</MenuItem>
              {tournaments.map((torneo) => (
                <MenuItem key={torneo.id} value={torneo.id}>
                  {torneo.name}
                </MenuItem>
              ))}
            </TextField>
          )}

          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
            <Field.Select
              name="group"
              label={t('group')}
              InputLabelProps={{ shrink: true }}
              disabled={!isAdminOrCoach}
            >
              <MenuItem
                key={currentEvent?.group}
                value={currentEvent?.group}
                sx={{ textTransform: 'capitalize' }}
              >
                {t(currentEvent?.group)}
              </MenuItem>
            </Field.Select>

            {currentEvent?.id && currentEvent?.hasDetails && (
              <Button
                size="medium"
                color="inherit"
                endIcon={<Iconify icon="eva:arrow-ios-forward-fill" width={18} sx={{ ml: -0.5 }} />}
                onClick={() => router.push(paths.dashboard.admin.tour.details(currentEvent.id))}
              >
                {t('label_go_to_post')}
              </Button>
            )}
          </Stack>

          <Field.MobileDateTimePicker
            name="start"
            label={t('start_date')}
            disabled={!isAdminOrCoach}
          />

          <Field.MobileDateTimePicker
            name="end"
            label={t('end_date')}
            slotProps={{
              textField: {
                error: dateError,
                helperText: dateError ? t('label_end_date_must_be_later') : null,
              },
            }}
            disabled={!isAdminOrCoach}
          />

          <Controller
            name="color"
            control={control}
            render={({ field }) => (
              <ColorPicker
                selected={field.value}
                onSelectColor={(color) => field.onChange(color)}
                colors={colorOptions}
              />
            )}
            disabled={!isAdminOrCoach}
          />
        </Stack>
      </Scrollbar>

      <DialogActions sx={{ flexShrink: 0 }}>
        {!!currentEvent?.id && isAdminOrCoach && (
          <Tooltip title={t('label_delete_event')}>
            <IconButton onClick={onDelete}>
              <Iconify icon="solar:trash-bin-trash-bold" />
            </IconButton>
          </Tooltip>
        )}

        <Box sx={{ flexGrow: 1 }} />

        <Button variant="outlined" color="inherit" onClick={onClose}>
          {t('label_close')}
        </Button>

        {isAdminOrCoach && (
          <LoadingButton
            type="submit"
            variant="contained"
            loading={isSubmitting}
            disabled={dateError}
          >
            {t('save_changes')}
          </LoadingButton>
        )}
      </DialogActions>
    </Form>
  );
}
