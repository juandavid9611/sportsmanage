import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMemo, useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Switch from '@mui/material/Switch';
import Divider from '@mui/material/Divider';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import InputAdornment from '@mui/material/InputAdornment';
import FormControlLabel from '@mui/material/FormControlLabel';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { hasSalePrice } from 'src/utils/product-price';
import { UNLIMITED_STOCK } from 'src/utils/product-stock';

import {
  createProduct,
  updateProduct,
  deleteProduct,
  useGetProducts,
  uploadProductImages,
} from 'src/actions/product';
import {
  PRODUCT_SIZE_OPTIONS,
  PRODUCT_GENDER_OPTIONS,
  PRODUCT_SLEEVE_OPTIONS,
  PRODUCT_CATEGORY_OPTIONS_ES,
} from 'src/_mock';

import { toast } from 'src/components/snackbar';
import { Form, Field, schemaHelper } from 'src/components/hook-form';

import { ProductComboEditor } from './product-combo-editor';
import {
  isCombo,
  newEditorItem,
  comboToEditor,
  editorToCombo,
  comboEditorError,
} from './combo-logic';

// ----------------------------------------------------------------------

// "colors" is kept as the field/payload key for API compatibility, but for this club store
// it means the sleeve (Manga corta / Manga larga); it replaced Local/Visitante on 2026-11-25.
const SLEEVE_OPTIONS = PRODUCT_SLEEVE_OPTIONS.map((value) => ({ value, label: value }));

// Categories offered: the usual ones plus every category already used by a product of the club.
function categoryOptions(products) {
  const all = [...PRODUCT_CATEGORY_OPTIONS_ES, ...(products || []).map((p) => p.category)];
  return all
    .map((c) => (c || '').trim())
    .filter((c, i, list) => c && list.indexOf(c) === i)
    .sort((a, b) => a.localeCompare(b, 'es'));
}

export function getNewProductSchema(t) {
  return zod
    .object({
      name: zod.string().min(1, { message: t('name_required') }),
      description: schemaHelper.editor({
        message: { required_error: t('description_required') },
      }),
      // One image is enough (the shared helper asks for 2 by default).
      // At least one image, except for a combo: without its own it shows those of its products.
      images: zod.array(zod.custom()),
      code: zod.string().min(1, { message: t('label_product_code_required') }),
      quantity: zod
        .number({ invalid_type_error: t('label_quantity_required') })
        .int()
        .min(0, { message: t('label_quantity_not_negative') }),
      available: zod
        .number()
        .int()
        .min(0, { message: t('label_quantity_not_negative') }),
      // Optional: a product such as the registration has no sizes nor jersey location; a combo takes
      // the sizes of each of its products.
      isCombo: zod.boolean(),
      personalization: zod.boolean(),
      colors: zod.string().array(),
      sizes: zod.string().array(),
      gender: zod
        .string()
        .array()
        .nonempty({ message: t('label_choose_at_least_one_option') }),
      price: zod.number().min(1, { message: t('label_price_not_zero') }),
      // Not required. priceSale 0 / empty means "no discount" and is never sent to the API.
      category: zod
        .string({ invalid_type_error: t('label_product_category_required') })
        .trim()
        .min(1, { message: t('label_product_category_required') }),
      priceSale: zod.number().min(0),
      subDescription: zod.string(),
      taxes: zod.number().min(0, { message: t('label_taxes_not_negative') }),
      isPublished: zod.boolean(),
    })
    .superRefine((data, ctx) => {
      if (!data.isCombo && !data.images.length) {
        ctx.addIssue({
          code: zod.ZodIssueCode.custom,
          path: ['images'],
          message: t('label_images_required'),
        });
      }
      if (data.priceSale > 0 && data.priceSale >= data.price) {
        ctx.addIssue({
          code: zod.ZodIssueCode.custom,
          path: ['priceSale'],
          message: t('label_sale_price_lower'),
        });
      }
    });
}

// Body for POST/PUT /products. Contract: `available` is the sellable stock (= quantity on
// create); `priceSale` is sent only when it is a real discount, and cleared with an explicit
// null on edit when the product had one and the field was emptied. The sale label is derived
// by the API from priceSale, so it is not sent.
function buildProductPayload(data, currentProduct, comboEditor) {
  const payload = {
    name: data.name.trim(),
    category: data.category,
    price: data.price,
    // No quantity in the form: new products get the "unlimited" stock; an edit keeps the stored one.
    ...(currentProduct ? {} : { quantity: UNLIMITED_STOCK, available: UNLIMITED_STOCK }),
    taxes: data.taxes,
    publish: data.isPublished ? 'published' : 'draft',
    code: data.code,
    // sku/tags/newLabel dropped from the form (not relevant for this club store); kept in the
    // payload with safe defaults in case the API still expects the keys.
    sku: currentProduct?.sku || data.code,
    description: data.description,
    subDescription: data.subDescription,
    gender: data.gender,
    tags: currentProduct?.tags || [],
    colors: data.colors,
    sizes: data.sizes,
    newLabel: currentProduct?.newLabel || { enabled: false, content: '' },
    images: data.images,
  };

  // Inside a combo, a personalized product (the uniform) asks for the name and number to print.
  payload.personalization = !data.isCombo && !!data.personalization;

  if (data.isCombo) {
    payload.combo = editorToCombo(comboEditor);
    payload.colors = [];
    payload.sizes = [];
  } else if (currentProduct?.combo) {
    payload.combo = null; // no longer a combo
  }

  if (data.priceSale > 0) {
    payload.priceSale = data.priceSale;
  } else if (currentProduct?.priceSale != null) {
    payload.priceSale = null;
  }

  return payload;
}

// A new combo starts with what every pretemporada combo has: registration + uniform.
// A new combo starts with one empty item; the admin picks the products already created.
function initialComboEditor(product) {
  if (isCombo(product)) return comboToEditor(product.combo);
  const editor = comboToEditor(null);
  editor.items = [newEditorItem()];
  return editor;
}

// ----------------------------------------------------------------------

export function ProductNewEditForm({ currentProduct }) {
  const { t } = useTranslation();
  const router = useRouter();

  const [includeTaxes, setIncludeTaxes] = useState(false);
  // Set when the product was created but its images failed to upload (create is not atomic).
  const [orphan, setOrphan] = useState(null);
  const [orphanBusy, setOrphanBusy] = useState(false);
  const [comboEditor, setComboEditor] = useState(() => initialComboEditor(currentProduct));
  const { products: catalog, productsLoading: catalogLoading } = useGetProducts();

  const defaultValues = useMemo(
    () => ({
      name: currentProduct?.name || '',
      description: currentProduct?.description || '',
      subDescription: currentProduct?.subDescription || '',
      images: currentProduct?.images || [],
      //
      code: currentProduct?.code || '',
      price: currentProduct?.price || 0,
      quantity: currentProduct?.quantity ?? UNLIMITED_STOCK,
      available: currentProduct?.available ?? UNLIMITED_STOCK,
      priceSale: currentProduct && hasSalePrice(currentProduct) ? currentProduct.priceSale : 0,
      isPublished: currentProduct ? currentProduct.publish !== 'draft' : true,
      taxes: currentProduct?.taxes || 0,
      gender: currentProduct?.gender || [],
      category: currentProduct?.category || PRODUCT_CATEGORY_OPTIONS_ES[0],
      colors: currentProduct?.colors || [],
      sizes: currentProduct?.sizes || [],
      isCombo: isCombo(currentProduct),
      personalization: !!currentProduct?.personalization,
    }),
    [currentProduct]
  );

  const NewProductSchema = useMemo(() => getNewProductSchema(t), [t]);

  const methods = useForm({
    resolver: zodResolver(NewProductSchema),
    defaultValues,
  });

  const {
    reset,
    watch,
    setValue,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const values = watch();

  useEffect(() => {
    if (currentProduct) {
      reset(defaultValues);
      setComboEditor(initialComboEditor(currentProduct));
    }
  }, [currentProduct, defaultValues, reset]);

  useEffect(() => {
    if (includeTaxes) {
      setValue('taxes', 0);
    } else {
      setValue('taxes', currentProduct?.taxes || 0);
    }
  }, [currentProduct?.taxes, includeTaxes, setValue]);

  const onSubmit = handleSubmit(async (data) => {
    if (data.isCombo) {
      const problem = comboEditorError(comboEditor);
      if (problem) {
        toast.error(t(problem.key, problem.values));
        return;
      }
    }
    const payload = buildProductPayload(data, currentProduct, comboEditor);

    try {
      if (currentProduct) {
        await updateProduct(currentProduct.id, payload, currentProduct.images || []);
        toast.success(t('update_success'));
      } else {
        await createProduct(payload);
        toast.success(t('create_success'));
      }
    } catch (error) {
      if (error.imageUploadFailed) {
        setOrphan({ product: error.product, files: data.images });
        toast.error(t('label_product_images_upload_failed'));
      } else {
        toast.error(error.message || t('label_product_save_failed'));
      }
      return;
    }

    router.push(paths.dashboard.product.root);
  });

  const handleRetryImages = useCallback(async () => {
    setOrphanBusy(true);
    try {
      await uploadProductImages(orphan.product.id, orphan.files);
      toast.success(t('create_success'));
      router.push(paths.dashboard.product.root);
    } catch (error) {
      toast.error(error.message || t('label_product_images_upload_failed'));
    } finally {
      setOrphanBusy(false);
    }
  }, [orphan, router, t]);

  const handleDeleteOrphan = useCallback(async () => {
    setOrphanBusy(true);
    try {
      await deleteProduct(orphan.product.id);
      setOrphan(null);
      toast.success(t('delete_success'));
    } catch (error) {
      toast.error(error.message || t('label_failed_to_delete_product'));
    } finally {
      setOrphanBusy(false);
    }
  }, [orphan, t]);

  const handleRemoveFile = useCallback(
    (inputFile) => {
      const filtered = values.images && values.images?.filter((file) => file !== inputFile);
      setValue('images', filtered);
    },
    [setValue, values.images]
  );

  const handleRemoveAllFiles = useCallback(() => {
    setValue('images', [], { shouldValidate: true });
  }, [setValue]);

  const handleChangeIncludeTaxes = useCallback((event) => {
    setIncludeTaxes(event.target.checked);
  }, []);

  const renderDetails = (
    <Card>
      <CardHeader
        title={t('details')}
        subheader={t('label_title_short_description_image')}
        sx={{ mb: 3 }}
      />

      <Divider />

      <Stack spacing={3} sx={{ p: 3 }}>
        <Field.Text name="name" label={t('label_product_name')} />

        <Field.Text name="subDescription" label={t('label_sub_description')} multiline rows={4} />

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('label_content')}</Typography>
          <Field.Editor name="description" sx={{ maxHeight: 480 }} />
        </Stack>

        <Stack spacing={1.5}>
          <Typography variant="subtitle2">{t('images')}</Typography>
          {values.isCombo && (
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_combo_images_help')}
            </Typography>
          )}
          <Field.Upload
            multiple
            thumbnail
            name="images"
            maxSize={3145728}
            onRemove={handleRemoveFile}
            onRemoveAll={handleRemoveAllFiles}
            accept={{ 'image/jpeg': [], 'image/png': [], 'image/webp': [], 'image/gif': [] }}
          />
        </Stack>
      </Stack>
    </Card>
  );

  const renderProperties = (
    <Card>
      <CardHeader
        title={t('label_properties')}
        subheader={t('payment_request_properties')}
        sx={{ mb: 3 }}
      />

      <Divider />

      <Stack spacing={3} sx={{ p: 3 }}>
        <Box
          columnGap={2}
          rowGap={3}
          display="grid"
          gridTemplateColumns={{ xs: 'repeat(1, 1fr)', md: 'repeat(2, 1fr)' }}
        >
          <Field.Text name="code" label={t('label_product_code')} />

          {/* Pick an existing category or type a new one. */}
          <Field.Autocomplete
            freeSolo
            name="category"
            label={t('category')}
            helperText={t('label_product_category_help')}
            options={categoryOptions(catalog)}
            onInputChange={(event, value) => {
              if (event) setValue('category', value, { shouldValidate: true });
            }}
          />

          {!values.isCombo && (
            <Field.MultiSelect
              checkbox
              name="colors"
              label={t('label_jersey_location')}
              options={SLEEVE_OPTIONS}
            />
          )}

          {!values.isCombo && (
            <Field.MultiSelect
              checkbox
              name="sizes"
              label={t('label_sizes')}
              options={PRODUCT_SIZE_OPTIONS}
            />
          )}
        </Box>

        <Stack spacing={1}>
          <Typography variant="subtitle2">{t('label_gender')}</Typography>
          <Field.MultiCheckbox row name="gender" options={PRODUCT_GENDER_OPTIONS} sx={{ gap: 2 }} />
        </Stack>

        {!values.isCombo && (
          <Field.Switch
            name="personalization"
            label={t('label_product_personalization')}
            helperText={t('label_product_personalization_help')}
          />
        )}
      </Stack>
    </Card>
  );

  const renderCombo = (
    <Card>
      <CardHeader
        title={t('label_combo')}
        subheader={t('label_combo_subheader')}
        action={<Field.Switch name="isCombo" label={t('label_combo_is_combo')} />}
        sx={{ mb: 3 }}
      />

      {values.isCombo && (
        <>
          <Divider />
          <Box sx={{ p: 3 }}>
            <ProductComboEditor
              value={comboEditor}
              onChange={setComboEditor}
              products={catalog}
              productsLoading={catalogLoading}
              selfId={currentProduct?.id}
            />
          </Box>
        </>
      )}
    </Card>
  );

  const renderPricing = (
    <Card>
      <CardHeader
        title={t('label_pricing')}
        subheader={t('label_price_related_inputs')}
        sx={{ mb: 3 }}
      />

      <Divider />

      <Stack spacing={3} sx={{ p: 3 }}>
        <Field.Text
          name="price"
          label={t('regular_price')}
          placeholder="0.00"
          type="number"
          InputLabelProps={{ shrink: true }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <Box component="span" sx={{ color: 'text.disabled' }}>
                  $
                </Box>
              </InputAdornment>
            ),
          }}
        />

        <Field.Text
          name="priceSale"
          label={t('label_sale_price')}
          helperText={t('label_sale_price_helper')}
          placeholder="0.00"
          type="number"
          InputLabelProps={{ shrink: true }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <Box component="span" sx={{ color: 'text.disabled' }}>
                  $
                </Box>
              </InputAdornment>
            ),
          }}
        />

        <FormControlLabel
          control={
            <Switch id="toggle-taxes" checked={includeTaxes} onChange={handleChangeIncludeTaxes} />
          }
          label={t('label_price_includes_taxes')}
        />

        {!includeTaxes && (
          <Field.Text
            name="taxes"
            label={t('label_tax_percent')}
            placeholder="0.00"
            type="number"
            InputLabelProps={{ shrink: true }}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <Box component="span" sx={{ color: 'text.disabled' }}>
                    %
                  </Box>
                </InputAdornment>
              ),
            }}
          />
        )}
      </Stack>
    </Card>
  );

  const renderOrphan = !!orphan && (
    <Alert severity="error">
      <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
        {t('label_product_images_upload_failed')}
      </Typography>

      <Typography variant="body2" sx={{ mb: 2 }}>
        {t('label_product_images_upload_failed_desc')}
      </Typography>

      <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
        <LoadingButton
          size="small"
          variant="contained"
          loading={orphanBusy}
          onClick={handleRetryImages}
        >
          {t('label_retry_image_upload')}
        </LoadingButton>

        <Button
          size="small"
          color="error"
          variant="soft"
          disabled={orphanBusy}
          onClick={handleDeleteOrphan}
        >
          {t('label_delete_product')}
        </Button>
      </Stack>
    </Alert>
  );

  const renderActions = (
    <Stack spacing={3} direction="row" alignItems="center" flexWrap="wrap">
      <Field.Switch name="isPublished" label={t('label_publish')} sx={{ pl: 3, flexGrow: 1 }} />

      <LoadingButton
        type="submit"
        variant="contained"
        size="large"
        loading={isSubmitting}
        disabled={!!orphan}
      >
        {!currentProduct ? t('label_create_product') : t('save_changes')}
      </LoadingButton>
    </Stack>
  );

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Stack spacing={{ xs: 3, md: 5 }} sx={{ mx: 'auto', maxWidth: { xs: 720, xl: 880 } }}>
        {renderDetails}

        {renderProperties}

        {renderCombo}

        {renderPricing}

        {renderOrphan}

        {renderActions}
      </Stack>
    </Form>
  );
}
