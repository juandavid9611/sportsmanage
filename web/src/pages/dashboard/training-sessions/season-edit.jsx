import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { useParams } from 'src/routes/hooks';

import { CONFIG } from 'src/config-global';

import { SeasonEditView } from 'src/sections/training/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  const { id } = useParams();
  return (
    <>
      <Helmet>
        <title>{`${t('season_edit')} | ${t('label_dashboard')} - ${CONFIG.site.name}`}</title>
      </Helmet>

      <SeasonEditView id={id} />
    </>
  );
}
