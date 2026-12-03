import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { CONFIG } from 'src/config-global';

import { MyPlayerCardView } from 'src/sections/player-card/view';

// ----------------------------------------------------------------------

export default function MyPlayerCardPage() {
  const { t } = useTranslation();
  const metadata = { title: `${t('player_card_nav')} | ${CONFIG.site.name}` };

  return (
    <>
      <Helmet>
        <title>{metadata.title}</title>
      </Helmet>

      <MyPlayerCardView />
    </>
  );
}
