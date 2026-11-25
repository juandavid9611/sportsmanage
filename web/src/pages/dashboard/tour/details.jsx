import { useMemo } from 'react';
import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { useParams } from 'src/routes/hooks';

import { toClubEventView } from 'src/utils/club-event-view';

import { CONFIG } from 'src/config-global';
import { useGetClubEvent } from 'src/actions/club-events';

import { SplashScreen } from 'src/components/loading-screen';

import { TourDetailsView } from 'src/sections/tour/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  const metadata = {
    title: `${t('page_title_event_details')} | ${t('label_dashboard')} - ${CONFIG.site.name}`,
  };

  const { id = '' } = useParams();

  const { clubEvent, clubEventLoading } = useGetClubEvent(id);
  const tour = useMemo(() => toClubEventView(clubEvent), [clubEvent]);

  return (
    <>
      <Helmet>
        <title> {metadata.title}</title>
      </Helmet>

      {clubEventLoading ? <SplashScreen /> : <TourDetailsView tour={tour} />}
    </>
  );
}
