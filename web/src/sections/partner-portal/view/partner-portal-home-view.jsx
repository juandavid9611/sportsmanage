import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Typography from '@mui/material/Typography';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetPartnerPortalMe } from 'src/actions/partners';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';

// ----------------------------------------------------------------------

const NEXT_BY_TYPE = {
  comercial: [
    {
      icon: 'solar:bag-4-bold-duotone',
      title: 'Mis productos',
      text: 'Publica productos con el precio del convenio.',
    },
    {
      icon: 'solar:cart-large-2-bold-duotone',
      title: 'Pedidos',
      text: 'Recibe y gestiona los pedidos de los jugadores.',
    },
  ],
  salud: [
    {
      icon: 'solar:user-heart-bold-duotone',
      title: 'Jugadores remitidos',
      text: 'Solo los que el club te remita y hayan autorizado.',
    },
    {
      icon: 'solar:calendar-mark-bold-duotone',
      title: 'Sesiones',
      text: 'Registra asistencia y evolución desde el celular.',
    },
  ],
};

export function PartnerPortalHomeView() {
  const { t } = useTranslation();
  const { portal, portalLoading, portalError } = useGetPartnerPortalMe();

  if (portalLoading) return <LoadingScreen />;

  if (portalError || !portal) {
    return (
      <DashboardContent>
        <EmptyContent
          filled
          title="No tienes acceso al portal en este club"
          description={
            portalError?.message || 'Pide al administrador del club que active tu acceso.'
          }
          sx={{ py: 10 }}
        />
      </DashboardContent>
    );
  }

  const { partner, clubs } = portal;

  return (
    <DashboardContent maxWidth="md">
      <Stack spacing={3}>
        <Card sx={{ p: { xs: 2.5, md: 3 } }}>
          <Stack direction="row" spacing={2} alignItems="center">
            <Avatar
              src={partner.logoUrl || undefined}
              alt={partner.name}
              sx={{ width: 56, height: 56, bgcolor: 'primary.lighter', color: 'primary.dark' }}
            >
              {partner.name.charAt(0).toUpperCase()}
            </Avatar>
            <Stack spacing={0.5} sx={{ minWidth: 0 }}>
              <Typography variant="h5" noWrap>
                {partner.name}
              </Typography>
              <Stack direction="row" spacing={1}>
                <Label variant="soft" color="info">
                  {t(
                    portal.role || (partner.type === 'salud' ? 'aliado_salud' : 'aliado_comercial')
                  )}
                </Label>
              </Stack>
            </Stack>
          </Stack>
        </Card>

        <Card sx={{ p: { xs: 2.5, md: 3 } }}>
          <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
            {clubs.length === 1 ? 'Club con el que trabajas' : 'Clubes con los que trabajas'}
          </Typography>
          <Stack spacing={1}>
            {clubs.map((club) => (
              <Stack
                key={club.accountId}
                direction="row"
                spacing={1.5}
                alignItems="center"
                sx={{ p: 1.5, borderRadius: 1.5, bgcolor: (th) => th.palette.background.neutral }}
              >
                <Iconify
                  icon="solar:shield-star-bold-duotone"
                  width={24}
                  sx={{ color: 'primary.main' }}
                />
                <Typography variant="body2">{club.name}</Typography>
              </Stack>
            ))}
          </Stack>
        </Card>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">Muy pronto en tu portal</Typography>
          {(NEXT_BY_TYPE[partner.type] || []).map((item) => (
            <Card key={item.title} sx={{ p: 2 }}>
              <Stack direction="row" spacing={2} alignItems="center">
                <Iconify
                  icon={item.icon}
                  width={32}
                  sx={{ color: 'text.disabled', flexShrink: 0 }}
                />
                <Stack>
                  <Typography variant="subtitle2">{item.title}</Typography>
                  <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                    {item.text}
                  </Typography>
                </Stack>
              </Stack>
            </Card>
          ))}
        </Stack>
      </Stack>
    </DashboardContent>
  );
}
