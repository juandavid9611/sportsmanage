import { z as zod } from 'zod';
import { useMemo, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import { Switch, FormControlLabel } from '@mui/material';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { useAccountType } from 'src/hooks/use-account-type';

import { fData } from 'src/utils/format-number';
import {
  saveProfile,
  profileNoticeKind,
  buildProfileUpdate,
  DEFAULT_SHIRT_NUMBER,
  REQUIRED_PROFILE_FIELDS,
  getMissingProfileFields,
} from 'src/utils/profile-completion';

import { uploadFileToS3 } from 'src/actions/filesS3';
import {
  updateUser,
  enableUser,
  disableUser,
  revalidateUser,
  updateAvatarUrl,
  generatePresignedUrl,
} from 'src/actions/user';

import { toast } from 'src/components/snackbar';
import { Form, Field, schemaHelper } from 'src/components/hook-form';

import { UserWorkspaceCard } from './user-workspace-card';
import { useProfileCompletionAsked } from './profile-completion-gate';

// // ----------------------------------------------------------------------

export function getNewUserSchema(t) {
  return zod.object({
    // The fields the profile gate checks, built from its own list so the two cannot drift apart. `trim()` makes
    // whitespace-only text an error on the field instead of a save the gate still treats as blank.
    ...Object.fromEntries(
      REQUIRED_PROFILE_FIELDS.map(({ key, requiredKey }) => [
        key,
        zod
          .string()
          .trim()
          .min(1, { message: t(requiredKey) }),
      ])
    ),
    email: zod
      .string()
      .min(1, { message: t('email_required') })
      .email({ message: t('email_invalid') }),
    country: schemaHelper.objectOrNull({
      message: { required_error: t('country_required') },
    }),
    city: zod.string().min(1, { message: t('city_required') }),
    avatarUrl: zod.string().nullable(),
    shirtNumber: zod.string().min(1, { message: t('shirt_number_required') }),
  });
}

export function UserNewEditForm({ currentUser, isAdmin, sidebar }) {
  const router = useRouter();
  const { t } = useTranslation();

  const NewUserSchema = useMemo(() => getNewUserSchema(t), [t]);

  const defaultValues = useMemo(
    () => ({
      id: currentUser?.id || '',
      name: currentUser?.name || '',
      identityCardNumber: currentUser?.identityCardNumber || '',
      email: currentUser?.email || '',
      phoneNumber: currentUser?.phoneNumber || '',
      country: currentUser?.country || 'Colombia',
      city: currentUser?.city || 'Bogota',
      address: currentUser?.address || '',
      rh: currentUser?.rh || '',
      eps: currentUser?.eps || '',
      emergencyContactName: currentUser?.emergencyContactName || '',
      emergencyContactPhoneNumber: currentUser?.emergencyContactPhoneNumber || '',
      emergencyContactRelationship: currentUser?.emergencyContactRelationship || '',
      status: currentUser?.status || 'pending',
      confirmationStatus: currentUser?.confirmationStatus || 'pending',
      avatarUrl: currentUser?.avatarUrl || null,
      // A string, as the schema expects. Profiles without one (older users, "") show "0", which buildProfileUpdate
      // does not send unless the player types a number.
      shirtNumber: String(currentUser?.shirtNumber || DEFAULT_SHIRT_NUMBER),
    }),
    [currentUser]
  );

  const methods = useForm({
    mode: 'onSubmit',
    resolver: zodResolver(NewUserSchema),
    defaultValues,
  });

  const {
    watch,
    setValue,
    control,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const values = watch();

  const accountType = useAccountType();
  const askedToComplete = useProfileCompletionAsked();

  // Fields still blank in the saved profile (not the live form): the same check that gates players out of the app.
  const missingFields = useMemo(() => getMissingProfileFields(currentUser), [currentUser]);
  const noticeKind = profileNoticeKind({
    missingCount: missingFields.length,
    accountType,
    ownEditBlocked: !isAdmin && askedToComplete,
  });
  const noticeKey = {
    blocking: 'label_profile_incomplete_own',
    neutral: isAdmin ? 'label_profile_incomplete_admin' : 'label_profile_incomplete_self',
  }[noticeKind];

  const onSubmit = handleSubmit(async (data) => {
    try {
      // Waits for the saved profile before leaving, so the profile gate on the next page reads it and does not
      // flash with the old, incomplete one.
      await saveProfile({
        userId: currentUser.id,
        update: buildProfileUpdate(data, currentUser),
        updateUser,
        revalidateUser,
      });
      toast.success(t('update_success'));
      if (isAdmin) {
        router.push(paths.dashboard.admin.user.list);
      } else {
        router.push(paths.dashboard.root);
      }
    } catch (error) {
      toast.error(error.message);
    }
  });

  const handleDropAvatar = useCallback(
    async (acceptedFiles) => {
      const file = acceptedFiles[0];
      const response = await generatePresignedUrl(values.id, file);
      const getPresignedUrl = response.urls.get_presigned_url;
      const putPresignedUrl = response.urls.put_presigned_url;
      const fileKey = response.urls.key;
      const uploadFilePromise = uploadFileToS3(file, putPresignedUrl);
      const updateAvatarUrlPromise = await updateAvatarUrl(values.id, fileKey);
      const allPromises = Promise.all([uploadFilePromise, updateAvatarUrlPromise]);
      toast.promise(allPromises, {
        loading: t('label_loading'),
        success: () => t('label_all_files_uploaded'),
        error: t('label_file_upload_error'),
      });
      setValue('avatarUrl', getPresignedUrl);
    },
    [setValue, values.id, t]
  );

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      {noticeKind && (
        <Alert severity={noticeKind === 'blocking' ? 'warning' : 'info'} sx={{ mb: 3 }}>
          {t(noticeKey, { fields: missingFields.map((field) => t(field.labelKey)).join(', ') })}
          {noticeKind === 'blocking' && ` ${t('label_profile_na_hint')}`}
        </Alert>
      )}
      <Grid container spacing={3}>
        <Grid xs={12} md={4}>
          <UserWorkspaceCard />
          <Card sx={{ pt: 10, pb: 5, px: 3 }}>
            <Box sx={{ mb: 5 }}>
              <Field.UploadAvatar
                name="avatarUrl"
                maxSize={3145728}
                onDrop={handleDropAvatar}
                helperText={
                  <Typography
                    variant="caption"
                    sx={{
                      mt: 3,
                      mx: 'auto',
                      display: 'block',
                      textAlign: 'center',
                      color: 'text.disabled',
                    }}
                  >
                    {t('label_allowed_image_formats')}
                    <br /> {t('label_max_size_of')} {fData(3145728)}
                  </Typography>
                }
              />
              {currentUser && (
                <FormControlLabel
                  labelPlacement="start"
                  disabled={!isAdmin}
                  control={
                    <Controller
                      name="status"
                      control={control}
                      render={({ field }) => (
                        <Switch
                          {...field}
                          checked={field.value === 'disabled'}
                          onChange={(event) => {
                            field.onChange(event.target.checked ? 'disabled' : 'active');
                            if (event.target.checked) {
                              disableUser(currentUser.id);
                            } else {
                              enableUser(currentUser.id);
                            }
                          }}
                        />
                      )}
                    />
                  }
                  label={
                    <>
                      <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
                        {t('disabled')}
                      </Typography>
                      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                        {t('label_disabled_user_body')}
                      </Typography>
                    </>
                  }
                  sx={{
                    mx: 0,
                    mb: 3,
                    width: 1,
                    justifyContent: 'space-between',
                  }}
                />
              )}
            </Box>
          </Card>
          {sidebar}
        </Grid>

        <Grid xs={12} md={8}>
          <Card spacing={3} sx={{ p: 3 }}>
            <Box
              rowGap={3}
              columnGap={2}
              display="grid"
              gridTemplateColumns={{
                xs: 'repeat(1, 1fr)',
                sm: 'repeat(2, 1fr)',
              }}
            >
              <Field.Text name="name" label={t('full_name')} />
              <Field.Text name="identityCardNumber" label={t('identity_card')} />
              <Field.Text name="email" label={t('email_address')} disabled />
              <Field.Text name="phoneNumber" label={t('phone_number')} />

              <Field.CountrySelect
                fullWidth
                name="country"
                label={t('country')}
                placeholder={t('label_choose_a_country')}
              />
              <Field.Text name="city" label={t('city')} />
              <Field.Text name="address" label={t('address')} />
              <Field.Text name="rh" label={t('rh')} />
              <Field.Text name="eps" label={t('eps')} />
              <Field.Text name="shirtNumber" label={t('shirt_number')} />
            </Box>

            <Stack spacing={3} px={3} py={3}>
              <Typography variant="subtitle2">{t('label_emergency_contact')}</Typography>
            </Stack>

            <Box
              rowGap={3}
              columnGap={2}
              display="grid"
              gridTemplateColumns={{
                xs: 'repeat(1, 1fr)',
                sm: 'repeat(2, 1fr)',
              }}
            >
              <Field.Text name="emergencyContactName" label={t('name')} />
              <Field.Text name="emergencyContactPhoneNumber" label={t('phone_number')} />
              <Field.Text name="emergencyContactRelationship" label={t('relationship')} />
            </Box>

            <Stack alignItems="flex-end" sx={{ mt: 3 }}>
              <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
                {!currentUser ? t('create_user') : t('save_changes')}
              </LoadingButton>
            </Stack>
          </Card>
        </Grid>
      </Grid>
    </Form>
  );
}
