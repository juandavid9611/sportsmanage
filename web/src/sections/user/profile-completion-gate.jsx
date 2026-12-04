import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Typography from '@mui/material/Typography';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { paths } from 'src/routes/paths';
import { useRouter, usePathname } from 'src/routes/hooks';

import { useAccountType } from 'src/hooks/use-account-type';

import {
  isProfileEditPath,
  getMissingProfileFields,
  shouldAskProfileCompletion,
} from 'src/utils/profile-completion';

import { useGetUser } from 'src/actions/user';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { SignOutButton } from 'src/layouts/components/sign-out-button';

import { Iconify } from 'src/components/iconify';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

// Whether the signed-in person is asked to complete their profile: a player (role `user` in every membership of
// the active account, see isPlayerOnly) of a club account. The admin "Tu vista" preview is ignored on purpose: an
// admin previewing as a player is still an admin.
export function useProfileCompletionAsked() {
  const { user } = useAuthContext();
  const accountType = useAccountType();
  const { workspaces } = useWorkspace();
  const accountRole = user?.accountsRoles?.[user?.activeAccountId];
  return !!user?.id && shouldAskProfileCompletion({ accountRole, workspaces, accountType });
}

// Blocks the dashboard for a player whose personal data is incomplete, until they fill it in on their own profile
// page. It reads the profile with the same SWR key as that page, and the form refreshes that key before leaving
// the page, so saving closes it without a reload.
export function ProfileCompletionGate() {
  const { user } = useAuthContext();
  const asked = useProfileCompletionAsked();

  // useGetUser always fetches; outside the gate's audience we don't render this component at all.
  if (!asked) return null;
  return <ProfileCompletionDialog userId={user.id} />;
}

function ProfileCompletionDialog({ userId }) {
  const { t } = useTranslation();
  const router = useRouter();
  const pathname = usePathname();

  // If this request fails or is slow, `profile` stays empty and the gate stays closed (fails open).
  const { user: profile } = useGetUser(userId);
  const missing = getMissingProfileFields(profile);

  const editPath = paths.dashboard.user.ownEdit(userId);

  if (!missing.length || isProfileEditPath(pathname, editPath)) return null;

  // No onClose: MUI then ignores Esc and clicks outside, and traps focus inside the dialog.
  return (
    <Dialog
      open
      fullWidth
      maxWidth="xs"
      aria-labelledby="profile-gate-title"
      aria-describedby="profile-gate-body"
    >
      <Box
        sx={{
          mx: 'auto',
          mt: 4,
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

      <DialogTitle id="profile-gate-title" sx={{ textAlign: 'center', pb: 1 }}>
        {t('label_profile_gate_title')}
      </DialogTitle>

      <DialogContent sx={{ textAlign: 'center' }}>
        <Typography
          id="profile-gate-body"
          variant="body2"
          sx={{ color: 'text.secondary', mb: 2.5 }}
        >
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

        <Typography variant="caption" sx={{ display: 'block', color: 'text.secondary', mt: 2 }}>
          {t('label_profile_na_hint')}
        </Typography>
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
