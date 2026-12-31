import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerShopAdminOrdersView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Pedidos a aliados - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerShopAdminOrdersView />
    </>
  );
}
