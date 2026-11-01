import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: node --test src/utils/upload-errors.test.js
// (ESM puro: rutas relativas con extensión, sin el alias `src/`).
/* eslint-disable import/extensions */
import { uploadFileToS3 } from '../actions/filesS3.js';
import { UploadError, uploadErrorKey, rejectionErrorKey } from './upload-errors.js';

const file = { name: 'comprobante.jpg', type: 'image/jpeg' };

async function failWith(fetchImpl) {
  const original = globalThis.fetch;
  globalThis.fetch = fetchImpl;
  let caught;
  try {
    await uploadFileToS3(file, 'https://bucket.s3.amazonaws.com/k');
  } catch (error) {
    caught = error;
  } finally {
    globalThis.fetch = original;
  }
  assert.ok(caught, 'debía rechazar');
  return caught;
}

test('Safari "Load failed" (TypeError de fetch) pasa a ser un error de red tipificado', async () => {
  const error = await failWith(() => Promise.reject(new TypeError('Load failed')));
  assert.ok(error instanceof UploadError);
  assert.equal(error.code, 'network');
  assert.notEqual(error.message, 'Load failed');
});

test('un 403/400 de S3 conserva el status', async () => {
  const error = await failWith(() => Promise.resolve({ ok: false, status: 403 }));
  assert.ok(error instanceof UploadError);
  assert.equal(error.code, 'http');
  assert.equal(error.status, 403);
});

test('uploadErrorKey: sin conexión gana sobre cualquier otro error', () => {
  const error = new UploadError('network');
  assert.equal(uploadErrorKey(error, { online: false }), 'label_upload_error_offline');
});

test('uploadErrorKey: fallo de red con conexión', () => {
  assert.equal(uploadErrorKey(new UploadError('network'), { online: true }), 'label_upload_error_network');
});

test('uploadErrorKey: enlace vencido o rechazado (400/403) pide reintentar', () => {
  assert.equal(uploadErrorKey(new UploadError('http', 403), { online: true }), 'label_upload_error_expired');
  assert.equal(uploadErrorKey(new UploadError('http', 400), { online: true }), 'label_upload_error_expired');
});

test('uploadErrorKey: archivo demasiado grande (413) y errores del servidor', () => {
  assert.equal(uploadErrorKey(new UploadError('http', 413), { online: true }), 'label_upload_error_too_large');
  assert.equal(uploadErrorKey(new UploadError('http', 503), { online: true }), 'label_upload_error_server');
});

test('uploadErrorKey: errores ajenos (p. ej. el 409 del backend) no se enmascaran', () => {
  assert.equal(uploadErrorKey(new Error('ya existe'), { online: true }), null);
  assert.equal(uploadErrorKey(undefined, { online: true }), null);
});

test('rejectionErrorKey traduce los códigos de react-dropzone', () => {
  assert.equal(rejectionErrorKey('file-too-large'), 'label_upload_rejected_too_large');
  assert.equal(rejectionErrorKey('file-invalid-type'), 'label_upload_rejected_type');
  assert.equal(rejectionErrorKey('too-many-files'), 'label_upload_rejected_count');
  assert.equal(rejectionErrorKey('otro'), null);
});
