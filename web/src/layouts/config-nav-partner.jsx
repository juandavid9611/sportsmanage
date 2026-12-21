import { paths } from 'src/routes/paths';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// Menú del portal de aliados según su rol: el comercial tiene su tienda; el de salud tendrá sus remitidos (fase 3).
export function getPartnerNavData(role) {
  const items = [
    {
      title: 'Inicio',
      path: paths.partnerPortal.root,
      icon: <Iconify icon="solar:home-2-bold-duotone" />,
    },
  ];
  if (role === 'aliado_comercial') {
    items.push(
      {
        title: 'Mis productos',
        path: paths.partnerPortal.products,
        icon: <Iconify icon="solar:bag-4-bold-duotone" />,
      },
      {
        title: 'Pedidos',
        path: paths.partnerPortal.orders,
        icon: <Iconify icon="solar:cart-large-2-bold-duotone" />,
      }
    );
  }
  return [{ subheader: 'Portal de aliados', items }];
}
