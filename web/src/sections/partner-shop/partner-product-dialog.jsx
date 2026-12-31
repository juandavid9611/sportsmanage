import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';

import Stack from '@mui/material/Stack';
import Dialog from '@mui/material/Dialog';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import { useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import useMediaQuery from '@mui/material/useMediaQuery';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import InputAdornment from '@mui/material/InputAdornment';

import { PHOTO_ERROR_KEYS, describeUploadFailure } from 'src/utils/upload-errors';
import {
  needsApproval,
  productPayload,
  productFormValues,
  PRODUCT_CATEGORIES,
} from 'src/utils/partner-shop';

import { savePartnerProduct } from 'src/actions/partner-shop';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

// ----------------------------------------------------------------------

const money = zod.union([zod.string(), zod.number()]);

const ProductSchema = zod
  .object({
    name: zod.string().trim().min(1, { message: 'El nombre es obligatorio' }).max(150),
    description: zod.string().max(2000),
    category: zod.string().min(1, { message: 'Elige una categoría' }),
    price: money.refine((v) => v !== '' && Number(v) > 0, { message: 'Ingresa el precio normal' }),
    priceSale: money,
    trackStock: zod.boolean(),
    stock: money,
    paused: zod.boolean(),
    images: zod.array(zod.any()),
  })
  .refine(
    (v) => v.priceSale === '' || v.priceSale == null || Number(v.priceSale) < Number(v.price),
    {
      path: ['priceSale'],
      message: 'El precio para el club debe ser menor que el normal',
    }
  )
  .refine((v) => !v.trackStock || Number(v.stock) >= 0, {
    path: ['stock'],
    message: 'Stock no válido',
  });

const PESOS = { startAdornment: <InputAdornment position="start">$</InputAdornment> };

// `product` es la fila viva de la lista: tras un 409 de stock se refresca y `stockBase` queda al día, sin perder lo
// que la persona ya escribió (keepDirtyValues; por eso las fotos se marcan con shouldDirty). `onSaved(product)`: el producto ya existe aunque fallen las fotos.
export function PartnerProductDialog({ open, onClose, product, onSaved }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'));
  const isEdit = !!product;

  const methods = useForm({
    resolver: zodResolver(ProductSchema),
    values: productFormValues(product),
    resetOptions: { keepDirtyValues: true },
  });

  const {
    watch,
    setValue,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const images = watch('images');
  const trackStock = watch('trackStock');

  const onSubmit = handleSubmit(async (values) => {
    try {
      const saved = await savePartnerProduct(
        product?.id,
        productPayload(values, product ? productFormValues(product) : null),
        values.images
      );
      const done = isEdit ? 'Producto actualizado' : 'Producto publicado';
      toast.success(
        needsApproval(saved)
          ? 'Guardado. Saldrá en la Tienda cuando el club apruebe el precio'
          : done
      );
      onClose();
    } catch (error) {
      if (error?.imageUploadFailed) {
        onSaved?.(error.product); // pasa a editar lo guardado: reintentar sube las fotos, no crea otro producto
        const reason =
          describeUploadFailure(error, { online: navigator.onLine, t, keys: PHOTO_ERROR_KEYS }) ||
          error.message;
        toast.error(
          `El producto se guardó, pero las fotos no subieron. ${reason} Pulsa Guardar para reintentar.`
        );
        return;
      }
      toast.error(error?.message || 'No se pudo guardar el producto');
    }
  });

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" fullScreen={fullScreen}>
      <Form methods={methods} onSubmit={onSubmit}>
        <DialogTitle>{isEdit ? 'Editar producto' : 'Nuevo producto'}</DialogTitle>

        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Stack spacing={1}>
              <Typography variant="subtitle2">Fotos</Typography>
              <Field.Upload
                multiple
                thumbnail
                name="images"
                maxSize={5242880}
                onRemove={(file) =>
                  setValue(
                    'images',
                    images.filter((f) => f !== file),
                    { shouldDirty: true }
                  )
                }
                onRemoveAll={() => setValue('images', [], { shouldDirty: true })}
                accept={{ 'image/jpeg': [], 'image/png': [], 'image/webp': [] }}
              />
            </Stack>

            <Field.Text name="name" label="Nombre" />
            <Field.Text name="description" label="Descripción" multiline minRows={3} />

            <Field.Select name="category" label="Categoría">
              {PRODUCT_CATEGORIES.map((option) => (
                <MenuItem key={option} value={option}>
                  {option}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.Text name="price" label="Precio normal" type="number" InputProps={PESOS} />
            <Field.Text
              name="priceSale"
              label="Precio para el club"
              type="number"
              InputProps={PESOS}
              helperText="Lo que recibes por cada unidad. El club define el precio al jugador a partir de este valor. Déjalo vacío si no das descuento."
            />

            <Field.Switch
              name="trackStock"
              label="Controlar stock"
              helperText={
                trackStock
                  ? 'Cuando se agote, no se podrá pedir.'
                  : 'Siempre disponible (servicios, pedidos sobre medida).'
              }
            />
            {trackStock && <Field.Text name="stock" label="Unidades disponibles" type="number" />}

            <Field.Switch
              name="paused"
              label="Pausado"
              helperText="Un producto pausado no aparece en la tienda del club."
            />
          </Stack>
        </DialogContent>

        <DialogActions>
          <Button variant="soft" color="inherit" onClick={onClose}>
            Cancelar
          </Button>
          <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
            {isEdit ? 'Guardar' : 'Publicar'}
          </LoadingButton>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
