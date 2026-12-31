import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerPortalHomeView } from 'src/sections/partner-portal/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Portal de aliados - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerPortalHomeView />
    </>
  );
}
