import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: node --test src/utils/upload-errors.test.js
// (ESM puro: rutas relativas con extensión, sin el alias `src/`).
/* eslint-disable import/extensions */
import { uploadFileToS3, MAX_BUFFERED_FILE_BYTES } from '../actions/filesS3.js';
import { UploadError, uploadErrorKey, rejectionErrorKey } from './upload-errors.js';

const bytes = new ArrayBuffer(8);
const file = { name: 'comprobante.jpg', type: 'image/jpeg', arrayBuffer: async () => bytes };
const noSleep = async () => {};
const URL_S3 = 'https://bucket.s3.amazonaws.com/k';

async function failWith(fetchImpl) {
  const original = globalThis.fetch;
  globalThis.fetch = fetchImpl;
  let caught;
  try {
    await uploadFileToS3(file, URL_S3, { sleep: noSleep });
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

// --- Lectura previa y reintentos ---------------------------------------------

async function run(fetchImpl, f = file) {
  const calls = [];
  const sleeps = [];
  const original = globalThis.fetch;
  globalThis.fetch = (...args) => {
    calls.push(args);
    return fetchImpl(calls.length, ...args);
  };
  let result;
  let caught;
  try {
    result = await uploadFileToS3(f, URL_S3, { sleep: async (ms) => sleeps.push(ms) });
  } catch (error) {
    caught = error;
  } finally {
    globalThis.fetch = original;
  }
  return { calls, sleeps, result, caught };
}

const ok = { ok: true, status: 200 };

test('éxito directo: un solo PUT con los bytes leídos y el Content-Type del archivo', async () => {
  const { calls, sleeps, result, caught } = await run(async () => ok);
  assert.equal(caught, undefined);
  assert.equal(result, ok);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], URL_S3);
  assert.equal(calls[0][1].method, 'PUT');
  assert.equal(calls[0][1].body, bytes);
  assert.deepEqual(calls[0][1].headers, { 'Content-Type': 'image/jpeg' });
  assert.deepEqual(sleeps, []);
});

test('archivo grande: se pasa el File directo, sin leerlo a memoria', async () => {
  let reads = 0;
  const big = {
    ...file,
    size: MAX_BUFFERED_FILE_BYTES + 1,
    arrayBuffer: async () => {
      reads += 1;
      return bytes;
    },
  };
  const { calls, caught } = await run(async () => ok, big);
  assert.equal(caught, undefined);
  assert.equal(reads, 0);
  assert.equal(calls[0][1].body, big);
});

test('archivo justo en el umbral o más pequeño: se lee a memoria como antes', async () => {
  const edge = { ...file, size: MAX_BUFFERED_FILE_BYTES };
  const { calls } = await run(async () => ok, edge);
  assert.equal(calls[0][1].body, bytes);
});

test('archivo grande: los reintentos de red reenvían el mismo File', async () => {
  const big = { ...file, size: MAX_BUFFERED_FILE_BYTES + 1 };
  const { calls, caught } = await run(async (n) => {
    if (n < 3) throw new TypeError('Load failed');
    return ok;
  }, big);
  assert.equal(caught, undefined);
  assert.equal(calls.length, 3);
  assert.ok(calls.every((c) => c[1].body === big));
});

test('archivo sin type (iPhone): el PUT usa el tipo deducido de la extensión', async () => {
  const heic = { ...file, name: 'IMG_0001.HEIC', type: '' };
  const { calls, caught } = await run(async () => ok, heic);
  assert.equal(caught, undefined);
  assert.deepEqual(calls[0][1].headers, { 'Content-Type': 'image/heic' });
});

test('éxito al segundo intento tras un fallo de red, mismo PUT a la misma URL', async () => {
  const { calls, sleeps, result, caught } = await run(async (n) => {
    if (n === 1) throw new TypeError('Load failed');
    return ok;
  });
  assert.equal(caught, undefined);
  assert.equal(result, ok);
  assert.equal(calls.length, 2);
  assert.equal(calls[1][0], URL_S3);
  assert.equal(calls[1][1].body, bytes);
  assert.deepEqual(sleeps, [1000]);
});

test('la red falla 3 veces: error de red tras exactamente 3 intentos y esperas 1 s y 3 s', async () => {
  const { calls, sleeps, caught } = await run(async () => {
    throw new TypeError('Load failed');
  });
  assert.ok(caught instanceof UploadError);
  assert.equal(caught.code, 'network');
  assert.equal(calls.length, 3);
  assert.deepEqual(sleeps, [1000, 3000]);
});

test('un 403 de S3 no se reintenta y conserva el status', async () => {
  const { calls, sleeps, caught } = await run(async () => ({ ok: false, status: 403 }));
  assert.ok(caught instanceof UploadError);
  assert.equal(caught.code, 'http');
  assert.equal(caught.status, 403);
  assert.equal(calls.length, 1);
  assert.deepEqual(sleeps, []);
});

test('si no se puede leer el archivo: error "read" y fetch nunca se llama', async () => {
  const unreadable = {
    ...file,
    arrayBuffer: async () => {
      throw new DOMException('not readable', 'NotReadableError');
    },
  };
  const { calls, caught } = await run(async () => ok, unreadable);
  assert.ok(caught instanceof UploadError);
  assert.equal(caught.code, 'read');
  assert.equal(calls.length, 0);
});

test('uploadErrorKey: lectura fallida tiene su propio aviso, incluso sin conexión', () => {
  assert.equal(uploadErrorKey(new UploadError('read'), { online: true }), 'label_upload_error_unreadable');
  assert.equal(uploadErrorKey(new UploadError('read'), { online: false }), 'label_upload_error_unreadable');
});
