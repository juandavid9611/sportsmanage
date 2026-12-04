import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Typography from '@mui/material/Typography';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { paths } from 'src/routes/paths';
import { useRouter, usePathname } from 'src/routes/hooks';

import { useAccountType } from 'src/hooks/use-account-type';

import { getMissingProfileFields, shouldAskProfileCompletion } from 'src/utils/profile-completion';

import { useGetUser } from 'src/actions/user';
import { SignOutButton } from 'src/layouts/components/sign-out-button';

import { Iconify } from 'src/components/iconify';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

// Blocks the dashboard for a player whose personal data is incomplete, until they fill it in on their own profile
// page. It reads the profile with the same SWR key as that page, so saving the form (which revalidates /users)
// closes it without a reload.
export function ProfileCompletionGate() {
  const { user } = useAuthContext();
  const accountType = useAccountType();
  const role = user?.accountsRoles?.[user?.activeAccountId];
  const asked = !!user?.id && shouldAskProfileCompletion({ role, accountType });

  // useGetUser always fetches; outside the gate's audience we don't render this component at all.
  if (!asked) return null;
  return <ProfileCompletionDialog userId={user.id} />;
}

function ProfileCompletionDialog({ userId }) {
  const { t } = useTranslation();
  const router = useRouter();
  const pathname = usePathname();

  const { user: profile } = useGetUser(userId);
  const missing = getMissingProfileFields(profile);

  const editPath = paths.dashboard.user.ownEdit(userId);
  const onEditPage = pathname?.startsWith(editPath);

  if (!missing.length || onEditPage) return null;

  return (
    <Dialog open fullWidth maxWidth="xs" disableEscapeKeyDown>
      <DialogContent sx={{ pt: 4, textAlign: 'center' }}>
        <Box
          sx={{
            mx: 'auto',
            mb: 2,
            width: 64,
            height: 64,
            display: 'flex',
            borderRadius: '50%',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'warning.main',
            bgcolor: (theme) => theme.palette.background.neutral,
          }}
        >
          <Iconify icon="solar:user-id-bold-duotone" width={36} />
        </Box>

        <Typography variant="h6" sx={{ mb: 1 }}>
          {t('label_profile_gate_title')}
        </Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary', mb: 2.5 }}>
          {t('label_profile_gate_body')}
        </Typography>

        <Typography variant="overline" sx={{ display: 'block', color: 'text.disabled', mb: 1 }}>
          {t('label_profile_gate_missing')}
        </Typography>
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1, justifyContent: 'center' }}>
          {missing.map((field) => (
            <Chip
              key={field.key}
              size="small"
              variant="soft"
              color="warning"
              label={t(field.labelKey)}
            />
          ))}
        </Stack>
      </DialogContent>

      <DialogActions sx={{ flexDirection: 'column', gap: 1, px: 3, pb: 3 }}>
        <Button
          fullWidth
          size="large"
          variant="contained"
          startIcon={<Iconify icon="solar:pen-bold" />}
          onClick={() => router.push(editPath)}
        >
          {t('label_profile_gate_cta')}
        </Button>
        <SignOutButton sx={{ ml: '0 !important' }} />
      </DialogActions>
    </Dialog>
  );
}
