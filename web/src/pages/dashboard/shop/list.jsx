import { mutate } from 'swr';
import { useMemo } from 'react';
import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';

import { endpoints } from 'src/utils/axios';

import { CONFIG } from 'src/config-global';
import { useGetProducts } from 'src/actions/product';

import { ProductShopView } from 'src/sections/product/view';
import { publishedOnly } from 'src/sections/product/combo-logic';

// ----------------------------------------------------------------------

export default function Page() {
  const { t } = useTranslation();
  const metadata = { title: `${t('page_title_product_shop')} - ${CONFIG.appName}` };

  const { products, productsLoading, productsError } = useGetProducts();
  // The shop only shows published products, also to admins (drafts are managed in Productos).
  const published = useMemo(() => publishedOnly(products), [products]);

  return (
    <>
      <Helmet>
        <title> {metadata.title}</title>
      </Helmet>

      <ProductShopView
        products={published}
        loading={productsLoading}
        error={productsError}
        onRetry={() => mutate(endpoints.products)}
      />
    </>
  );
}
