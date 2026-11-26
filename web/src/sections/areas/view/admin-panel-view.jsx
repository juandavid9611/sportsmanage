import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Grid from '@mui/material/Unstable_Grid2';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { useGetUsers } from 'src/actions/user';
import { useGetOrders } from 'src/actions/order';
import { useGetProducts } from 'src/actions/product';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Iconify } from 'src/components/iconify';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PreviewBanner } from '../components';
import { countActiveUsers, countOrdersByStatus, countActiveProducts } from '../admin-panel-logic';

// ----------------------------------------------------------------------
// Panel administrativo v1 (plan 3.3, D15): three tiles from the endpoints the admin screens already use.
// Cognito admins only (AdminOnlyGuard on the route).

function AdminTile({ title, icon, href, loading, error, metrics }) {
  const { t } = useTranslation();

  return (
    <Card sx={{ height: 1, display: 'flex', flexDirection: 'column' }}>
      <CardHeader title={title} avatar={<Iconify icon={icon} width={28} />} />

      <Box sx={{ p: 3, flexGrow: 1 }}>
        {loading && <Skeleton variant="rounded" height={56} />}

        {!loading && error && (
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t('insight_error_generic')}
          </Typography>
        )}

        {!loading && !error && (
          <Stack direction="row" spacing={3} useFlexGap sx={{ flexWrap: 'wrap' }}>
            {metrics.map((metric) => (
              <Box key={metric.label}>
                <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }}>
                  {metric.label}
                </Typography>
                <Typography variant="h5">{metric.value}</Typography>
              </Box>
            ))}
          </Stack>
        )}
      </Box>

      <Box sx={{ px: 3, pb: 3 }}>
        <Button
          component={RouterLink}
          href={href}
          variant="soft"
          color="inherit"
          size="small"
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" width={16} />}
        >
          {t('label_view_all')}
        </Button>
      </Box>
    </Card>
  );
}

export function AdminPanelView() {
  const { t } = useTranslation();
  const { selectedWorkspace } = useWorkspace();

  const { orders, ordersLoading, ordersError } = useGetOrders();
  const { products, productsLoading, productsError } = useGetProducts();
  const { users, usersLoading, usersError } = useGetUsers(selectedWorkspace);

  const orderCounts = countOrdersByStatus(orders);
  const productCounts = countActiveProducts(products);
  const userCounts = countActiveUsers(users);

  return (
    <DashboardContent maxWidth={false}>
      <CustomBreadcrumbs
        heading={t('nav_area_admin')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_admin_panel') },
        ]}
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      <PreviewBanner />

      <Grid container spacing={3}>
        <Grid xs={12} md={6} lg={4}>
          <AdminTile
            title={t('nav_orders')}
            icon="solar:cart-3-bold"
            href={paths.dashboard.order.root}
            loading={ordersLoading}
            error={ordersError}
            metrics={[
              { label: t('pending'), value: orderCounts.pending },
              { label: t('order_status_processing'), value: orderCounts.processing },
              { label: t('paid'), value: orderCounts.paid },
            ]}
          />
        </Grid>

        <Grid xs={12} md={6} lg={4}>
          <AdminTile
            title={t('nav_products')}
            icon="solar:bag-bold-duotone"
            href={paths.dashboard.product.root}
            loading={productsLoading}
            error={productsError}
            metrics={[
              { label: t('admin_panel_active_products'), value: productCounts.active },
              { label: t('admin_panel_total'), value: productCounts.total },
            ]}
          />
        </Grid>

        <Grid xs={12} md={6} lg={4}>
          <AdminTile
            title={t('users')}
            icon="solar:users-group-rounded-bold-duotone"
            href={paths.dashboard.admin.user.list}
            loading={usersLoading || !selectedWorkspace}
            error={usersError}
            metrics={[
              {
                label: t('admin_panel_active_members', { name: selectedWorkspace?.name || '' }),
                value: userCounts.active,
              },
            ]}
          />
        </Grid>
      </Grid>
    </DashboardContent>
  );
}
