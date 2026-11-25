import { useState, useCallback } from 'react';

import { paths } from 'src/routes/paths';

import { useWorkspaceChangeRedirect } from 'src/hooks/use-workspace-change-redirect';

import { eventListPath } from 'src/utils/club-event-view';

import { CLUB_EVENT_PUBLISH_OPTIONS } from 'src/_mock';
import { DashboardContent } from 'src/layouts/dashboard';

import { SplashScreen } from 'src/components/loading-screen';

import { EVENT_LIST_ROUTES } from '../event-list-routes';
import { ClubEventDetailsContent } from '../club-event-details-content';
import { ClubEventDetailsBookers } from '../club-event-details-bookers';
import { ClubEventDetailsToolbar } from '../club-event-details-toolbar';
import { ClubEventDetailsManualBookers } from '../club-event-details-manual-bookers';

// ----------------------------------------------------------------------

export function ClubEventDetailsView({ clubEvent }) {
  const [publish, setPublish] = useState(clubEvent?.publish);

  const listPath = eventListPath(clubEvent, EVENT_LIST_ROUTES);
  const { isRedirecting } = useWorkspaceChangeRedirect(listPath);

  const handleChangePublish = useCallback((newValue) => {
    setPublish(newValue);
  }, []);

  if (isRedirecting) {
    return <SplashScreen />;
  }

  return (
    <DashboardContent>
      <ClubEventDetailsToolbar
        backLink={listPath}
        editLink={paths.dashboard.events.edit(`${clubEvent?.id}`)}
        liveLink="#"
        publish={publish || ''}
        onChangePublish={handleChangePublish}
        publishOptions={CLUB_EVENT_PUBLISH_OPTIONS}
      />

      <ClubEventDetailsContent clubEvent={clubEvent} />

      <ClubEventDetailsBookers
        clubEventId={clubEvent?.id}
        bookers={Object.values(clubEvent?.bookers || {})}
      />

      <ClubEventDetailsManualBookers clubEvent={clubEvent} />
    </DashboardContent>
  );
}
