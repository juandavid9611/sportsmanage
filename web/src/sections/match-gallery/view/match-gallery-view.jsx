import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';

import { useBoolean } from 'src/hooks/use-boolean';

import { toSlides, matchesWithMedia, newestMatchesFirst } from 'src/utils/match-gallery';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetClubEvents, removeClubEventMedia } from 'src/actions/club-events';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Lightbox } from 'src/components/lightbox';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { MatchGalleryCard } from '../match-gallery-card';
import { MatchGalleryUploadDialog } from '../match-gallery-upload-dialog';

// ----------------------------------------------------------------------

// "Galería": the photos and videos of the club's matches, newest match first. Every member sees them; admins and
// coaches upload and delete (the API allows only them).
export function MatchGalleryView() {
  const { t } = useTranslation();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const canEdit = workspaceRole === 'admin' || workspaceRole === 'coach';
  const workspaceId = selectedWorkspace?.id;

  const { clubEvents, clubEventsLoading } = useGetClubEvents({ workspaceId, type: 'match' });
  const matches = useMemo(() => newestMatchesFirst(clubEvents), [clubEvents]);
  const withMedia = useMemo(() => matchesWithMedia(clubEvents), [clubEvents]);

  const upload = useBoolean();
  const [uploadMatchId, setUploadMatchId] = useState(null);

  const [viewer, setViewer] = useState({ slides: [], index: -1 });

  const [toDelete, setToDelete] = useState(null); // { match, item }
  const [deleting, setDeleting] = useState(false);

  const openUpload = (match) => {
    setUploadMatchId(match?.id ?? null);
    upload.onTrue();
  };

  const handleDelete = async () => {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await removeClubEventMedia(toDelete.match.id, toDelete.item.key, workspaceId);
      toast.success(t('gallery_delete_success'));
      setToDelete(null);
    } catch (error) {
      toast.error(error?.message || t('gallery_delete_error'));
    } finally {
      setDeleting(false);
    }
  };

  const renderContent = () => {
    if (clubEventsLoading) return <LoadingScreen />;
    if (!withMedia.length) {
      return (
        <EmptyContent
          filled
          title={t('gallery_empty_title')}
          description={
            canEdit ? t('gallery_empty_description_editor') : t('gallery_empty_description')
          }
          action={
            canEdit && (
              <Button
                variant="contained"
                sx={{ mt: 3 }}
                startIcon={<Iconify icon="solar:upload-bold" />}
                onClick={() => openUpload(null)}
              >
                {t('gallery_upload_title')}
              </Button>
            )
          }
          sx={{ py: 10 }}
        />
      );
    }
    return (
      <Stack spacing={3}>
        {withMedia.map((match) => (
          <MatchGalleryCard
            key={match.id}
            match={match}
            canEdit={canEdit}
            onAdd={openUpload}
            onOpen={(m, index) => setViewer({ slides: toSlides(m.media), index })}
            onDelete={(m, item) => setToDelete({ match: m, item })}
          />
        ))}
      </Stack>
    );
  };

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('nav_gallery')}
        links={[
          { name: t('nav_dashboard'), href: paths.dashboard.root },
          { name: t('nav_gallery') },
        ]}
        action={
          canEdit && (
            <Button
              variant="contained"
              startIcon={<Iconify icon="solar:upload-bold" />}
              onClick={() => openUpload(null)}
            >
              {t('gallery_upload_title')}
            </Button>
          )
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      {renderContent()}

      <Lightbox
        slides={viewer.slides}
        index={viewer.index}
        open={viewer.index >= 0}
        close={() => setViewer({ slides: [], index: -1 })}
        onGetCurrentIndex={(index) => setViewer((v) => ({ ...v, index }))}
      />

      {canEdit && (
        <MatchGalleryUploadDialog
          open={upload.value}
          onClose={upload.onFalse}
          matches={matches}
          initialMatchId={uploadMatchId}
          workspaceId={workspaceId}
        />
      )}

      <ConfirmDialog
        open={!!toDelete}
        onClose={() => !deleting && setToDelete(null)}
        title={
          toDelete?.item.kind === 'video' ? t('gallery_delete_video') : t('gallery_delete_photo')
        }
        content={t('gallery_delete_confirm')}
        action={
          <LoadingButton
            variant="contained"
            color="error"
            loading={deleting}
            onClick={handleDelete}
          >
            {t('delete')}
          </LoadingButton>
        }
      />
    </DashboardContent>
  );
}
