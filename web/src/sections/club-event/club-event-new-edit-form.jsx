import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';
import { useRef, useMemo, useEffect, useCallback } from 'react';

import Chip from '@mui/material/Chip';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Switch from '@mui/material/Switch';
import Divider from '@mui/material/Divider';
import MenuItem from '@mui/material/MenuItem';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import FormControlLabel from '@mui/material/FormControlLabel';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { defaultStaff } from 'src/utils/career-view';
import { fIsAfter, fTimestamp } from 'src/utils/format-time';
import { toDetailsBody, eventListPath } from 'src/utils/club-event-view';

import { useGetUsers } from 'src/actions/user';
import { uploadFileToS3 } from 'src/actions/filesS3';
import { _tags, CLUB_EVENT_SERVICE_OPTIONS } from 'src/_mock';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetEngagementTournaments } from 'src/actions/engagement';
import {
  updateClubEvent,
  addClubEventImages,
  createStandaloneEvent,
  presignClubEventImages,
} from 'src/actions/club-events';

import { toast } from 'src/components/snackbar';
import { Form, Field, schemaHelper } from 'src/components/hook-form';

import { useAuthContext } from 'src/auth/hooks';

import { EVENT_LIST_ROUTES } from './event-list-routes';
import { IncrementerButton } from './components/incrementer-button';

// ----------------------------------------------------------------------

export function getNewClubEventSchema(t) {
  return zod
    .object({
      // Optional: with a tournament the new event is a match of that competition.
      competitionId: zod.string().optional(),
      name: zod.string().min(1, { message: t('name_required') }),
      content: schemaHelper.editor({
        message: { required_error: t('description_required') },
      }),
      // Coaching staff: user ids of the workspace.
      staff: zod.array(zod.string()),
      available: zod.object({
        startDate: schemaHelper.date({
          message: { required_error: t('label_start_date_required') },
        }),
        endDate: schemaHelper.date({
          message: { required_error: t('label_end_date_required') },
        }),
      }),
      // Optional: the location is edited on the calendar (a competition match may have none, and the field is
      // read-only here when editing).
      location: zod.string().nullable().optional(),
      services: zod
        .string()
        .array()
        .min(1, { message: t('label_must_have_at_least_1_item') }),
      tags: zod.string().array(),
      scores: zod.object({
        home: zod.number(),
        away: zod.number(),
      }),
    })
    .refine((data) => !fIsAfter(data.available.startDate, data.available.endDate), {
      message: t('label_end_date_cannot_be_earlier'),
      path: ['available.endDate'],
    });
}

export function ClubEventNewEditForm({ currentClubEvent }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { selectedWorkspace } = useWorkspace();
  const { users } = useGetUsers(selectedWorkspace);
  const usersById = useMemo(() => new Map(users.map((user) => [user.id, user])), [users]);
  const isEdit = !!currentClubEvent?.id;
  const { tournaments } = useGetEngagementTournaments(isEdit ? null : selectedWorkspace?.id);

  const defaultValues = useMemo(
    () => ({
      competitionId: currentClubEvent?.competitionId || '',
      name: currentClubEvent?.name || '',
      content: currentClubEvent?.content || '',
      images: currentClubEvent?.images || [],
      staff: currentClubEvent?.staff || [],
      available: {
        startDate: currentClubEvent?.available?.startDate || null,
        endDate: currentClubEvent?.available?.endDate || null,
      },
      location: currentClubEvent?.location || '',
      services: currentClubEvent?.services || [],
      tags: currentClubEvent?.tags || [],
      scores: {
        home: currentClubEvent?.scores?.home || 0,
        away: currentClubEvent?.scores?.away || 0,
      },
    }),
    [currentClubEvent]
  );

  const NewClubEventSchema = useMemo(() => getNewClubEventSchema(t), [t]);

  const methods = useForm({
    mode: 'all',
    resolver: zodResolver(NewClubEventSchema),
    defaultValues,
  });

  const {
    watch,
    reset,
    setValue,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const values = watch();

  useEffect(() => {
    if (currentClubEvent) {
      reset(defaultValues);
    }
  }, [currentClubEvent, defaultValues, reset]);

  // A new event starts with its creator as "Cuerpo técnico" when they coach this workspace (once, when the users
  // load; the field stays editable): the coach's career ("Trayectoria") counts the matches they are staff of.
  const { user: authUser } = useAuthContext();
  const coachIds = useMemo(
    () => defaultStaff(users, selectedWorkspace?.id, authUser?.id),
    [users, selectedWorkspace?.id, authUser?.id]
  );
  const staffDefaulted = useRef(false);
  useEffect(() => {
    if (isEdit || staffDefaulted.current || !coachIds.length) return;
    staffDefaulted.current = true;
    if (!methods.getValues('staff')?.length) setValue('staff', coachIds);
  }, [isEdit, coachIds, methods, setValue]);

  const onSubmit = handleSubmit(async (data) => {
    try {
      if (isEdit) {
        await updateClubEvent(currentClubEvent.id, toDetailsBody(data), selectedWorkspace?.id);
        toast.success(t('update_success'));
        reset();
        router.push(eventListPath(currentClubEvent, EVENT_LIST_ROUTES));
      } else {
        // A normal match (on the calendar, with details: it shows in Partidos) that notifies nobody, as the old
        // standalone create; with a tournament it is a match of that competition. Title, dates and location are
        // edited on the calendar afterwards.
        await createStandaloneEvent(
          {
            category: 'match',
            title: data.name,
            opponent: data.name,
            competition_id: data.competitionId || undefined,
            start_at: fTimestamp(data.available.startDate),
            end_at: fTimestamp(data.available.endDate) ?? undefined,
            location: data.location || undefined,
            ...toDetailsBody(data),
          },
          selectedWorkspace?.id
        );
        toast.success(t('create_success'));
        reset();
        router.push(paths.dashboard.events.root);
      }
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_event_save_error'));
    }
  });

  // Uploads the newly added files and sets them as the event's images (the API replaces the list).
  const handleUploadFiles = useCallback(async () => {
    const files = (values.images || []).filter((file) => typeof file !== 'string');
    if (!currentClubEvent?.id || !files.length) return;
    try {
      const response = await presignClubEventImages(currentClubEvent.id, files, selectedWorkspace?.id);
      const uploads = Promise.all(files.map((file) => uploadFileToS3(file, response.urls[file.name])));
      toast.promise(uploads, {
        loading: t('label_loading_ellipsis'),
        success: () => t('label_all_files_uploaded'),
        error: t('label_file_upload_error'),
      });
      await uploads;
      await addClubEventImages(
        currentClubEvent.id,
        files.map((file) => file.name),
        selectedWorkspace?.id
      );
    } catch (error) {
      console.error('File upload failed', error);
    }
  }, [currentClubEvent?.id, values.images, selectedWorkspace?.id, t]);

  const handleRemoveFile = useCallback(
    (inputFile) => {
      const filtered = values.images && values.images?.filter((file) => file !== inputFile);
      setValue('images', filtered, { shouldValidate: true });
    },
    [setValue, values.images]
  );

  const handleRemoveAllFiles = useCallback(() => {
    setValue('images', [], { shouldValidate: true });
  }, [setValue]);

  const renderDetails = (
    <Card>
      <CardHeader
        title={t('details')}
        subheader={t('label_title_short_description_image')}
        sx={{ mb: 3 }}
      />

      <Divider />

      <Stack spacing={3} sx={{ p: 3 }}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
          <Stack spacing={1.5} sx={{ flex: 1 }}>
            <Typography variant="subtitle2">{t('name')}</Typography>
            <Field.Text name="name" disabled={isEdit} />
          </Stack>
          <Stack spacing={1.5}>
            <Typography variant="subtitle2">{t('label_scoreboard')}</Typography>
            <Stack direction="row" spacing={2}>
              <Stack direction="row" spacing={1.5}>
                <Typography variant="caption">{t('label_home_team')}</Typography>
                <IncrementerButton
                  name="scores.home"
                  quantity={values.scores.home}
                  disabledDecrease={values.scores.home <= 1}
                  disabledIncrease={values.scores.home >= 10}
                  onIncrease={() => {
                    setValue('scores.home', values.scores.home + 1);
                  }}
                  onDecrease={() => setValue('scores.home', values.scores.home - 1)}
                />
              </Stack>
              <Stack direction="row" spacing={1.5}>
                <IncrementerButton
                  name="scores.away"
                  quantity={values.scores.away}
                  disabledDecrease={values.scores.away <= 1}
                  disabledIncrease={values.scores.away >= 20}
                  onIncrease={() => setValue('scores.away', values.scores.away + 1)}
                  onDecrease={() => setValue('scores.away', values.scores.away - 1)}
                />
                <Typography variant="caption">{t('label_away_team')}</Typography>
              </Stack>
            </Stack>
          </Stack>
        </Stack>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('label_content')}</Typography>
          <Field.Editor name="content" sx={{ maxHeight: 480 }} />
        </Stack>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('images')}</Typography>
          <Field.Upload
            multiple
            thumbnail
            name="images"
            maxSize={10145728}
            onRemove={handleRemoveFile}
            onRemoveAll={handleRemoveAllFiles}
            onUpload={isEdit ? handleUploadFiles : undefined}
          />
        </Stack>
      </Stack>
    </Card>
  );

  const renderProperties = (
    <Card>
      <CardHeader
        title={t('label_properties')}
        subheader={t('label_additional_functions_and_attributes')}
        sx={{ mb: 3 }}
      />

      <Divider />

      <Stack spacing={3} sx={{ p: 3 }}>
        <div>
          <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
            {t('label_staff')}
          </Typography>

          <Field.Autocomplete
            multiple
            name="staff"
            placeholder={t('label_plus_staff')}
            disableCloseOnSelect
            options={users.map((user) => user.id)}
            getOptionLabel={(id) => usersById.get(id)?.name || id}
            renderOption={(props, id) => (
              <li {...props} key={id}>
                <Avatar
                  alt={usersById.get(id)?.name}
                  src={usersById.get(id)?.avatarUrl}
                  sx={{ mr: 1, width: 24, height: 24, flexShrink: 0 }}
                />

                {usersById.get(id)?.name || id}
              </li>
            )}
            renderTags={(selected, getTagProps) =>
              selected.map((id, index) => (
                <Chip
                  {...getTagProps({ index })}
                  key={id}
                  size="small"
                  variant="soft"
                  label={usersById.get(id)?.name || id}
                  avatar={<Avatar alt={usersById.get(id)?.name} src={usersById.get(id)?.avatarUrl} />}
                />
              ))
            }
          />
        </div>

        {!isEdit && (
          <Stack spacing={1.5}>
            <Typography variant="subtitle2">{t('tournament')}</Typography>
            <Field.Select name="competitionId" label={t('label_tournament_optional')}>
              <MenuItem value="">{t('label_tournament_none')}</MenuItem>
              {tournaments.map((tournament) => (
                <MenuItem key={tournament.id} value={tournament.id}>
                  {tournament.name}
                </MenuItem>
              ))}
            </Field.Select>
          </Stack>
        )}

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('label_dates')}</Typography>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
            <Field.MobileDateTimePicker
              name="available.startDate"
              label={t('start_date')}
              disabled={isEdit}
            />
            <Field.MobileDateTimePicker
              name="available.endDate"
              label={t('end_date')}
              disabled={isEdit}
            />
          </Stack>
        </Stack>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('label_location')}</Typography>
          <Field.Text
            fullWidth
            name="location"
            placeholder={t('label_location')}
            disabled={isEdit}
          />
        </Stack>

        <Stack spacing={1}>
          <Typography variant="subtitle2">{t('label_services')}</Typography>
          <Field.MultiCheckbox
            name="services"
            options={CLUB_EVENT_SERVICE_OPTIONS}
            sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)' }}
          />
        </Stack>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('label_tags')}</Typography>
          <Field.Autocomplete
            name="tags"
            placeholder={t('label_plus_tags')}
            multiple
            freeSolo
            disableCloseOnSelect
            options={_tags.map((option) => option)}
            getOptionLabel={(option) => option}
            renderOption={(props, option) => (
              <li {...props} key={option}>
                {option}
              </li>
            )}
            renderTags={(selected, getTagProps) =>
              selected.map((option, index) => (
                <Chip
                  {...getTagProps({ index })}
                  key={option}
                  label={option}
                  size="small"
                  color="info"
                  variant="soft"
                />
              ))
            }
          />
        </Stack>
      </Stack>
    </Card>
  );

  const renderActions = (
    <Stack direction="row" alignItems="center" flexWrap="wrap">
      <FormControlLabel
        control={<Switch defaultChecked inputProps={{ id: 'publish-switch' }} />}
        label={t('label_publish')}
        sx={{ flexGrow: 1, pl: 3 }}
      />

      <LoadingButton
        type="submit"
        variant="contained"
        size="large"
        loading={isSubmitting}
        sx={{ ml: 2 }}
      >
        {!isEdit ? t('label_create_event') : t('save_changes')}
      </LoadingButton>
    </Stack>
  );

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Stack spacing={{ xs: 3, md: 5 }} sx={{ mx: 'auto', maxWidth: { xs: 720, xl: 880 } }}>
        {renderDetails}

        {renderProperties}

        {renderActions}
      </Stack>
    </Form>
  );
}
