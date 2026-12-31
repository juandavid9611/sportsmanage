import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerPricesView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Productos y precios - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerPricesView />
    </>
  );
}
