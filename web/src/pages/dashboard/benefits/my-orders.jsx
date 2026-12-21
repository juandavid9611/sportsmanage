import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { BenefitsMyOrdersView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Mis pedidos - ${CONFIG.site.name}`}</title>
      </Helmet>

      <BenefitsMyOrdersView />
    </>
  );
}
