import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';

import Stack from '@mui/material/Stack';
import Dialog from '@mui/material/Dialog';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import { useTheme } from '@mui/material/styles';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import useMediaQuery from '@mui/material/useMediaQuery';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';

import { PARTNER_TYPES } from 'src/utils/partners';

import { createPartner, updatePartner } from 'src/actions/partners';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

// ----------------------------------------------------------------------

const optionalEmail = zod
  .string()
  .trim()
  .max(200)
  .refine((value) => !value || /^\S+@\S+\.\S+$/.test(value), { message: 'Correo no válido' });

// Mismas reglas que el API (api/schemas/partners.py), para mostrar el error bajo el campo y no en un toast.
const SITE = /^(@[A-Za-z0-9._]{1,30}|https?:\/\/[^\s/@]+\.[^\s]+|[^\s/@:]+\.[^\s]+)$/i;
const HTTP_URL = /^https?:\/\/[^\s/$.?#][^\s]*\.[^\s]+$/i;

const optionalMatching = (pattern, message) =>
  zod
    .string()
    .trim()
    .max(200)
    .refine((value) => !value || pattern.test(value), { message });

const PartnerSchema = zod.object({
  name: zod.string().trim().min(1, { message: 'El nombre es obligatorio' }).max(120),
  type: zod.enum(['comercial', 'salud']),
  description: zod.string().trim().max(1000),
  contactName: zod.string().trim().max(200),
  contactEmail: optionalEmail,
  contactPhone: zod.string().trim().max(200),
  website: optionalMatching(
    SITE,
    'Escribe un sitio web (ej. miempresa.co) o un usuario de Instagram (ej. @miempresa)'
  ),
});

// Crea un aliado (queda activo en el club) o edita sus datos. El tipo no cambia después de crearlo: define el rol
// de sus usuarios (comercial o salud) y con él lo que pueden ver.
export function PartnerNewEditDialog({ open, onClose, currentPartner, onSaved }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'));
  const isEdit = !!currentPartner;

  const methods = useForm({
    mode: 'onSubmit',
    resolver: zodResolver(PartnerSchema),
    values: {
      name: currentPartner?.name ?? '',
      type: currentPartner?.type ?? 'comercial',
      description: currentPartner?.description ?? '',
      contactName: currentPartner?.contactName ?? '',
      contactEmail: currentPartner?.contactEmail ?? '',
      contactPhone: currentPartner?.contactPhone ?? '',
      website: currentPartner?.website ?? '',
    },
  });

  const {
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const onSubmit = handleSubmit(async (data) => {
    try {
      const saved = isEdit
        ? await updatePartner(currentPartner.id, { ...data, type: undefined })
        : await createPartner(data);
      toast.success(isEdit ? 'Aliado actualizado' : 'Aliado creado');
      onSaved?.(saved);
      onClose();
    } catch (error) {
      toast.error(error?.message || 'No se pudo guardar el aliado');
    }
  });

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" fullScreen={fullScreen}>
      <Form methods={methods} onSubmit={onSubmit}>
        <DialogTitle>{isEdit ? 'Editar aliado' : 'Nuevo aliado'}</DialogTitle>

        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Field.Text name="name" label="Nombre de la empresa" />

            <Field.Select
              name="type"
              label="Tipo de aliado"
              disabled={isEdit}
              helperText={t(
                PARTNER_TYPES.find((option) => option.value === methods.watch('type'))?.description
              )}
            >
              {PARTNER_TYPES.map((option) => (
                <MenuItem key={option.value} value={option.value}>
                  {t(option.label)}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.Text name="description" label="Descripción del convenio" multiline minRows={2} />
            <Field.Text name="contactName" label="Persona de contacto" />
            <Field.Text name="contactEmail" label="Correo de contacto" type="email" />
            <Field.Text name="contactPhone" label="Teléfono o WhatsApp" type="tel" />
            <Field.Text name="website" label="Sitio web o Instagram" />
          </Stack>
        </DialogContent>

        <DialogActions>
          <Button variant="soft" color="inherit" onClick={onClose}>
            Cancelar
          </Button>
          <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
            {isEdit ? 'Guardar' : 'Crear aliado'}
          </LoadingButton>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
