import { useState, useCallback } from 'react';

import { paths } from 'src/routes/paths';

import { useWorkspaceChangeRedirect } from 'src/hooks/use-workspace-change-redirect';

import { TOUR_PUBLISH_OPTIONS } from 'src/_mock';
import { DashboardContent } from 'src/layouts/dashboard';

import { SplashScreen } from 'src/components/loading-screen';

import { TourDetailsContent } from '../tour-details-content';
import { TourDetailsBookers } from '../tour-details-bookers';
import { TourDetailsToolbar } from '../tour-details-toolbar';
import { TourDetailsManualBookers } from '../tour-details-manual-bookers';

// ----------------------------------------------------------------------

export function TourDetailsView({ tour }) {
  const [publish, setPublish] = useState(tour?.publish);

  const { isRedirecting } = useWorkspaceChangeRedirect(paths.dashboard.events.root);

  const handleChangePublish = useCallback((newValue) => {
    setPublish(newValue);
  }, []);

  if (isRedirecting) {
    return <SplashScreen />;
  }

  return (
    <DashboardContent>
      <TourDetailsToolbar
        backLink={paths.dashboard.events.root}
        editLink={paths.dashboard.events.edit(`${tour?.id}`)}
        liveLink="#"
        publish={publish || ''}
        onChangePublish={handleChangePublish}
        publishOptions={TOUR_PUBLISH_OPTIONS}
      />

      <TourDetailsContent tour={tour} />

      <TourDetailsBookers
        tourId={tour?.id}
        bookers={Object.values(tour?.bookers || {})}
      />

      <TourDetailsManualBookers clubEvent={tour} />
    </DashboardContent>
  );
}
