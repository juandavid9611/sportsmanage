import { paths } from 'src/routes/paths';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// Menú del portal de aliados. Las secciones de productos/pedidos (comercial) y de remitidos (salud) llegan en las
// siguientes fases; por ahora el inicio muestra el aliado y sus clubes.
export function getPartnerNavData(t) {
  return [
    {
      subheader: t('partner_portal_title'),
      items: [
        {
          title: t('partner_nav_home'),
          path: paths.partnerPortal.root,
          icon: <Iconify icon="solar:home-2-bold-duotone" />,
        },
      ],
    },
  ];
}
