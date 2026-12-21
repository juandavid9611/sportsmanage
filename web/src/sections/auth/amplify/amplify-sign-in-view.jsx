import { z as zod } from 'zod';
import { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';

import Link from '@mui/material/Link';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import InputAdornment from '@mui/material/InputAdornment';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';
import { useRouter, useSearchParams } from 'src/routes/hooks';

import { useBoolean } from 'src/hooks/use-boolean';

import { Iconify } from 'src/components/iconify';
import { AnimateLogo1 } from 'src/components/animate';
import { Form, Field } from 'src/components/hook-form';

import { useAuthContext } from 'src/auth/hooks';
import { signInWithPassword } from 'src/auth/context/amplify';

// ----------------------------------------------------------------------

export function getSignInSchema(t) {
  return zod.object({
    email: zod
      .string()
      .min(1, { message: t('email_required') })
      .email({ message: t('email_invalid') }),
    password: zod
      .string()
      .min(1, { message: t('password_required') })
      .min(6, { message: t('password_min') }),
  });
}

// ----------------------------------------------------------------------

export function AmplifySignInView() {
  const router = useRouter();
  const { t } = useTranslation();
  // /aliados/login llega aquí con ?portal=aliados: mismo inicio de sesión, presentado como portal de aliados.
  const isPartnerPortal = useSearchParams().get('portal') === 'aliados';

  const password = useBoolean();

  const [errorMsg, setErrorMsg] = useState('');

  const { checkUserSession } = useAuthContext();

  const defaultValues = {
    email: '',
    password: '',
  };

  const SignInSchema = useMemo(() => getSignInSchema(t), [t]);

  const methods = useForm({
    resolver: zodResolver(SignInSchema),
    defaultValues,
  });

  const {
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const onSubmit = handleSubmit(async (data) => {
    try {
      const { isSignedIn, nextStep } = await signInWithPassword({
        username: data.email,
        password: data.password,
      });

      if (!isSignedIn) {
        if (nextStep?.signInStep === 'CONFIRM_SIGN_UP') {
          const searchParams = new URLSearchParams({ email: data.email }).toString();
          router.push(`${paths.auth.amplify.verify}?${searchParams}`);
          return;
        }

        setErrorMsg(t('something_went_wrong'));
        return;
      }

      await checkUserSession?.();

      router.refresh();
    } catch (error) {
      console.error(error);
      setErrorMsg(error instanceof Error ? error.message : error);
    }
  });

  const renderLogo = <AnimateLogo1 sx={{ mb: 3, mx: 'auto' }} />;

  const renderHead = isPartnerPortal ? (
    <Stack alignItems="center" spacing={1.5} sx={{ mb: 5 }}>
      <Typography variant="h5">Portal de aliados</Typography>
      <Typography variant="body2" sx={{ color: 'text.secondary', textAlign: 'center' }}>
        Entra con el correo y la contraseña que creaste al aceptar la invitación del club.
      </Typography>
    </Stack>
  ) : (
    <Stack alignItems="center" spacing={1.5} sx={{ mb: 5 }}>
      <Typography variant="h5">{t('sign_in_heading')}</Typography>

      <Stack direction="row" spacing={0.5}>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {t('no_account_yet')}
        </Typography>

        <Link component={RouterLink} href={paths.auth.amplify.signUp} variant="subtitle2">
          {t('sign_up_link')}
        </Link>
      </Stack>
    </Stack>
  );

  const renderForm = (
    <Stack spacing={3}>
      <Field.Text name="email" label={t('email_label')} InputLabelProps={{ shrink: true }} />

      <Stack spacing={1.5}>
        <Link
          component={RouterLink}
          href={paths.auth.amplify.resetPassword}
          variant="body2"
          color="inherit"
          sx={{ alignSelf: 'flex-end' }}
        >
          {t('forgot_password')}
        </Link>

        <Field.Text
          name="password"
          label={t('password')}
          placeholder={t('password_placeholder_hint')}
          type={password.value ? 'text' : 'password'}
          InputLabelProps={{ shrink: true }}
          InputProps={{
            endAdornment: (
              <InputAdornment position="end">
                <IconButton onClick={password.onToggle} edge="end">
                  <Iconify icon={password.value ? 'solar:eye-bold' : 'solar:eye-closed-bold'} />
                </IconButton>
              </InputAdornment>
            ),
          }}
        />
      </Stack>

      <LoadingButton
        fullWidth
        color="inherit"
        size="large"
        type="submit"
        variant="contained"
        loading={isSubmitting}
        loadingIndicator={t('signing_in')}
      >
        {t('sign_in')}
      </LoadingButton>
    </Stack>
  );

  return (
    <>
      {renderLogo}

      {renderHead}

      {!!errorMsg && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {errorMsg}
        </Alert>
      )}

      <Form methods={methods} onSubmit={onSubmit}>
        {renderForm}
      </Form>
    </>
  );
}
