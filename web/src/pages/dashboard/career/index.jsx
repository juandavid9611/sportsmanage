import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { CONFIG } from 'src/config-global';

import { CareerView } from 'src/sections/career/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  return (
    <>
      <Helmet>
        <title>{`${t('career_my_title')} | ${t('label_dashboard')} - ${CONFIG.site.name}`}</title>
      </Helmet>

      <CareerView />
    </>
  );
}
