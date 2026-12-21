import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { BenefitsView } from 'src/sections/partner-shop/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Beneficios - ${CONFIG.site.name}`}</title>
      </Helmet>

      <BenefitsView />
    </>
  );
}
