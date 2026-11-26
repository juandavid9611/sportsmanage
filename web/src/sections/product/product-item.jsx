import { useTranslation } from 'react-i18next';

import Fab from '@mui/material/Fab';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Link from '@mui/material/Link';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';
import { getLivePrice, hasSalePrice } from 'src/utils/product-price';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { isCombo } from './combo-logic';
import { ComboIncludes } from './product-combo-form';
import { useCheckoutContext } from '../checkout/context';
import { ProductItemImages } from './product-item-images';

// ----------------------------------------------------------------------

export function ProductItem({ product }) {
  const { t } = useTranslation();
  const checkout = useCheckoutContext();
  const router = useRouter();

  const { id, name, coverUrl, price, available, newLabel, saleLabel } = product;

  const colors = product.colors ?? [];
  const sizes = product.sizes ?? [];

  const onSale = hasSalePrice(product);
  const livePrice = getLivePrice(product);

  const linkTo = paths.dashboard.shop.details(id);
  const combo = isCombo(product) ? product.combo : null;

  const handleAddCart = async () => {
    // A combo needs its sizes, name and number: it is chosen in the product page.
    if (combo) {
      router.push(linkTo);
      return;
    }
    const newProduct = {
      id,
      name,
      coverUrl,
      available,
      price: livePrice, // live (discounted) price, display only: the server recomputes totals
      originalPrice: onSale ? price : undefined, // shows the discount in the cart / order summary
      colors: colors.length ? [colors[0]] : [],
      size: sizes[0] ?? '',
      quantity: 1,
    };
    try {
      checkout.onAddToCart(newProduct);
    } catch (error) {
      console.error(error);
    }
  };

  const renderLabels = (combo || newLabel?.enabled || saleLabel?.enabled) && (
    <Stack
      direction="row"
      alignItems="center"
      spacing={1}
      sx={{
        position: 'absolute',
        zIndex: 9,
        top: 16,
        right: 16,
      }}
    >
      {combo && (
        <Label variant="filled" color="primary">
          {t('label_combo')}
        </Label>
      )}
      {newLabel?.enabled && (
        <Label variant="filled" color="info">
          {newLabel.content}
        </Label>
      )}
      {saleLabel?.enabled && (
        <Label variant="filled" color="error">
          {saleLabel.content}
        </Label>
      )}
    </Stack>
  );

  const renderImg = (
    <Box sx={{ position: 'relative', p: 1 }}>
      {!!available && (
        <Fab
          color="warning"
          size="medium"
          className="add-cart-btn"
          onClick={handleAddCart}
          sx={{
            right: 16,
            bottom: 16,
            zIndex: 9,
            opacity: 0,
            position: 'absolute',
            transition: (theme) =>
              theme.transitions.create('all', {
                easing: theme.transitions.easing.easeInOut,
                duration: theme.transitions.duration.shorter,
              }),
          }}
        >
          <Iconify icon="solar:cart-plus-bold" width={24} />
        </Fab>
      )}

      <Tooltip title={!available && t('label_out_of_stock')} placement="bottom-end">
        {/* Several photos rotate on their own (preview); one photo stays fixed. */}
        <Box>
          <ProductItemImages
            product={product}
            sx={!available ? { opacity: 0.48, filter: 'grayscale(1)' } : undefined}
          />
        </Box>
      </Tooltip>
    </Box>
  );

  const renderContent = (
    <Stack spacing={2.5} sx={{ p: 3, pt: 2 }}>
      <Link component={RouterLink} href={linkTo} color="inherit" variant="subtitle2" noWrap>
        {name}
      </Link>

      {combo && <ComboIncludes combo={combo} />}

      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Stack direction="row" spacing={0.5}>
          {colors.map((color) => (
            <Chip key={color} label={color} size="small" variant="soft" />
          ))}
        </Stack>

        <Stack direction="row" spacing={0.5} sx={{ typography: 'subtitle1' }}>
          {onSale && (
            <Box component="span" sx={{ color: 'text.disabled', textDecoration: 'line-through' }}>
              {fCurrency(price)}
            </Box>
          )}

          <Box component="span">{fCurrency(livePrice)}</Box>
        </Stack>
      </Stack>
    </Stack>
  );

  return (
    <Card sx={{ '&:hover .add-cart-btn': { opacity: 1 } }}>
      {renderLabels}

      {renderImg}

      {renderContent}
    </Card>
  );
}
