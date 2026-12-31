import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerProductsView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Mis productos - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerProductsView />
    </>
  );
}
