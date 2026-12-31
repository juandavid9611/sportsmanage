import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerSettlementsView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Cuentas con aliados - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerSettlementsView />
    </>
  );
}
