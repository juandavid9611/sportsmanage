import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { CONFIG } from 'src/config-global';

import { WeekInboxView } from 'src/sections/training/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  return (
    <>
      <Helmet>
        <title>{`${t('training_inbox_title')} | ${t('label_dashboard')} - ${CONFIG.site.name}`}</title>
      </Helmet>

      <WeekInboxView />
    </>
  );
}
