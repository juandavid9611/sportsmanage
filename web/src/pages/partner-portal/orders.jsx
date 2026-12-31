import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerOrdersView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Pedidos - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerOrdersView />
    </>
  );
}
