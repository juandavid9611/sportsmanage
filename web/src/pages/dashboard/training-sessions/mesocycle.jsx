import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { useParams } from 'src/routes/hooks';

import { CONFIG } from 'src/config-global';

import { MesocycleView } from 'src/sections/training/view';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  const { id, mesocycleId } = useParams();
  return (
    <>
      <Helmet>
        <title>{`${t('season_mesocycle')} | ${t('label_dashboard')} - ${CONFIG.site.name}`}</title>
      </Helmet>

      <MesocycleView planId={id} mesocycleId={mesocycleId} />
    </>
  );
}
