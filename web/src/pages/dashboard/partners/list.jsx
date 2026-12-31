import { Helmet } from 'react-helmet-async';

import { CONFIG } from 'src/config-global';

import { PartnerListView } from 'src/sections/partners/view';

// ----------------------------------------------------------------------

export default function Page() {
  return (
    <>
      <Helmet>
        <title>{`Aliados - ${CONFIG.site.name}`}</title>
      </Helmet>

      <PartnerListView />
    </>
  );
}
