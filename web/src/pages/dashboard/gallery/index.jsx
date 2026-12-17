import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { CONFIG } from 'src/config-global';

import { MatchGalleryView } from 'src/sections/match-gallery/view';

// ----------------------------------------------------------------------

export default function MatchGalleryPage() {
  const { t } = useTranslation();
  const metadata = { title: `${t('nav_gallery')} | ${CONFIG.site.name}` };

  return (
    <>
      <Helmet>
        <title>{metadata.title}</title>
      </Helmet>

      <MatchGalleryView />
    </>
  );
}
