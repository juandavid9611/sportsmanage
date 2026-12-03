import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { useParams } from 'src/routes/hooks';

import { CONFIG } from 'src/config-global';

import { CareerView } from 'src/sections/career/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  const { userId = '' } = useParams();
  return (
    <>
      <Helmet>
        <title>{`${t('career_title')} | ${t('label_dashboard')} - ${CONFIG.site.name}`}</title>
      </Helmet>

      <CareerView userId={userId} />
    </>
  );
}
