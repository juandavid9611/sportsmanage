import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';

import { useWorkspace } from 'src/workspace/workspace-provider';

// ----------------------------------------------------------------------
// D16: the panels show the server's answer for the real caller; previewing as coach/player does not
// narrow it, so say so.

export function PreviewBanner({ sx }) {
  const { t } = useTranslation();
  const { previewRole } = useWorkspace();

  if (!previewRole) return null;

  return (
    <Alert severity="info" sx={{ mb: 3, ...sx }}>
      {t('insight_preview_banner')}
    </Alert>
  );
}
