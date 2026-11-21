// Tipo MIME de un archivo a subir, sin dependencias para poder probarlo con
// `node --test`. En iPhone `file.type` puede venir vacío (p. ej. archivos de
// iCloud); entonces se deduce de la extensión. El mismo valor debe usarse al
// pedir la URL prefirmada y en el PUT a S3, porque la firma incluye el Content-Type.
// Ruta relativa con extensión: `node --test` (ESM) no resuelve el alias `src/`.
/* eslint-disable import/extensions */
import { UploadError } from './upload-errors.js';

const CONTENT_TYPE_BY_EXTENSION = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  gif: 'image/gif',
  pdf: 'application/pdf',
};

// HEIC/HEIF no se aceptan en comprobantes: la URL de lectura se firma como
// image/png y Chrome de escritorio no puede mostrarlos.
const HEIC_TYPES = ['image/heic', 'image/heif'];
const HEIC_EXTENSIONS = ['heic', 'heif'];

const extensionOf = (file) => (file?.name || '').split('.').pop().toLowerCase();

export const isHeicFile = (file) =>
  HEIC_TYPES.includes((file?.type || '').toLowerCase()) ||
  HEIC_EXTENSIONS.includes(extensionOf(file));

// Si el archivo trae type se respeta; si no, se deduce de la extensión. Una
// extensión desconocida se rechaza (no se sube como application/octet-stream).
export function contentTypeFor(file) {
  if (file?.type) return file.type;
  const contentType = CONTENT_TYPE_BY_EXTENSION[extensionOf(file)];
  if (!contentType) throw new UploadError('type');
  return contentType;
}

// Comprobantes de pago: lanza UploadError('heic') si un HEIC/HEIF llega al código
// (el selector del iPhone con `image/*` ya lo convierte a JPEG).
export function assertReceiptFile(file) {
  if (isHeicFile(file)) throw new UploadError('heic');
}

// `accept` de react-dropzone SOLO para el campo de comprobantes de pagos. Las
// extensiones cubren iPhone, donde file.type puede venir vacío. Sin HEIC/HEIF.
export const RECEIPT_ACCEPT = {
  'image/jpeg': ['.jpg', '.jpeg'],
  'image/png': ['.png'],
  'image/webp': ['.webp'],
  'image/gif': ['.gif'],
};
