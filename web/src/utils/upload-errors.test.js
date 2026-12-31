import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: node --test src/utils/upload-errors.test.js
// (ESM puro: rutas relativas con extensión, sin el alias `src/`).
/* eslint-disable import/extensions */
import { RECEIPT_ACCEPT } from './upload-content-type.js';
import { uploadFileToS3, MAX_BUFFERED_FILE_BYTES } from '../actions/filesS3.js';
import {
  uploadAll,
  uploadGate,
  UploadError,
  rejectionError,
  uploadErrorKey,
  acceptedFormats,
  PHOTO_ERROR_KEYS,
  describeUploadFailure,
} from './upload-errors.js';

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
  assert.equal(
    uploadErrorKey(new UploadError('network'), { online: true }),
    'label_upload_error_network'
  );
});

test('uploadErrorKey: enlace vencido o rechazado (400/403) pide reintentar', () => {
  assert.equal(
    uploadErrorKey(new UploadError('http', 403), { online: true }),
    'label_upload_error_expired'
  );
  assert.equal(
    uploadErrorKey(new UploadError('http', 400), { online: true }),
    'label_upload_error_expired'
  );
});

test('uploadErrorKey: archivo demasiado grande (413) y errores del servidor', () => {
  assert.equal(
    uploadErrorKey(new UploadError('http', 413), { online: true }),
    'label_upload_error_too_large'
  );
  assert.equal(
    uploadErrorKey(new UploadError('http', 503), { online: true }),
    'label_upload_error_server'
  );
});

test('uploadErrorKey: errores ajenos (p. ej. el 409 del backend) no se enmascaran', () => {
  assert.equal(uploadErrorKey(new Error('ya existe'), { online: true }), null);
  assert.equal(uploadErrorKey(undefined, { online: true }), null);
});

test('rejectionError traduce los códigos de react-dropzone', () => {
  assert.deepEqual(rejectionError('file-too-large'), { key: 'label_upload_rejected_too_large' });
  assert.deepEqual(rejectionError('too-many-files'), { key: 'label_upload_rejected_count' });
  assert.equal(rejectionError('otro'), null);
});

test('formato no soportado: lista lo que de verdad acepta el campo', () => {
  assert.equal(acceptedFormats(RECEIPT_ACCEPT), 'JPG, PNG, WEBP, GIF');
  assert.deepEqual(rejectionError('file-invalid-type', RECEIPT_ACCEPT), {
    key: 'label_upload_rejected_type',
    values: { formats: 'JPG, PNG, WEBP, GIF' },
  });
});

test('formato no soportado con image/* o sin accept: mensaje genérico', () => {
  assert.equal(acceptedFormats({ 'image/*': [] }), null);
  assert.equal(acceptedFormats(undefined), null);
  assert.deepEqual(rejectionError('file-invalid-type', { 'image/*': [] }), {
    key: 'label_upload_rejected_type_any',
  });
  assert.deepEqual(rejectionError('file-invalid-type'), { key: 'label_upload_rejected_type_any' });
});

test('uploadErrorKey: tipo desconocido y HEIC tienen su propio aviso', () => {
  assert.equal(uploadErrorKey(new UploadError('type')), 'label_upload_error_type');
  assert.equal(uploadErrorKey(new UploadError('heic')), 'label_upload_error_heic');
});

test('uploadGate: el doble envío se bloquea mientras hay una subida en curso', () => {
  assert.equal(uploadGate({ uploading: true, installmentError: '' }), 'busy');
  assert.equal(uploadGate({ uploading: true, installmentError: 'x' }), 'busy');
  assert.equal(uploadGate({ uploading: false, installmentError: 'x' }), 'invalid');
  assert.equal(uploadGate({ uploading: false, installmentError: '' }), 'go');
  assert.equal(uploadGate({ uploading: false }), 'go');
});

const fakeT = (key, values) => (values ? `${key}:${JSON.stringify(values)}` : key);

test('uploadAll: si todos suben, devuelve los resultados', async () => {
  const files = [{ name: 'a' }, { name: 'b' }];
  const result = await uploadAll(files, async (f) => f.name.toUpperCase());
  assert.deepEqual(result, ['A', 'B']);
});

test('uploadAll: espera a todos y nombra los archivos que fallaron', async () => {
  const files = [{ name: 'a.jpg' }, { name: 'b.jpg' }, { name: 'c.jpg' }];
  let finished = 0;
  const uploadOne = async (f) => {
    if (f.name === 'a.jpg') throw new UploadError('http', 403);
    if (f.name === 'c.jpg') throw new UploadError('network');
    await new Promise((resolve) => setTimeout(resolve, 10));
    finished += 1;
  };
  await assert.rejects(uploadAll(files, uploadOne), (error) => {
    assert.ok(error instanceof UploadError);
    assert.equal(error.code, 'http');
    assert.deepEqual(error.fileNames, ['a.jpg', 'c.jpg']);
    return true;
  });
  assert.equal(finished, 1, 'el archivo lento terminó antes de rechazar');
});

test('uploadAll: labelOf permite mostrar el nombre sin prefijo', async () => {
  const files = [{ name: '20260101000000-foto.jpg' }];
  await assert.rejects(
    uploadAll(
      files,
      async () => {
        throw new UploadError('network');
      },
      (f) => f.name.slice(15)
    ),
    (error) => error.fileNames[0] === 'foto.jpg'
  );
});

test('uploadAll: un error que no es de subida igual dice qué archivo falló', async () => {
  await assert.rejects(
    uploadAll([{ name: 'x.jpg' }], async () => {
      throw new Error('boom');
    }),
    (error) =>
      error instanceof UploadError && error.fileNames[0] === 'x.jpg' && error.message === 'boom'
  );
});

test('describeUploadFailure: motivo + archivos que fallaron', () => {
  const error = new UploadError('http', 403);
  assert.equal(describeUploadFailure(error, { t: fakeT }), 'label_upload_error_expired');
  error.fileNames = ['a.jpg', 'b.jpg'];
  assert.equal(
    describeUploadFailure(error, { t: fakeT }),
    'label_upload_failed_files:{"names":"a.jpg, b.jpg"} label_upload_error_expired'
  );
  assert.equal(describeUploadFailure(new Error('409'), { t: fakeT }), null);
});

test('describeUploadFailure: una foto no habla del comprobante', () => {
  const describe = (error) => describeUploadFailure(error, { t: fakeT, keys: PHOTO_ERROR_KEYS });
  assert.equal(describe(new UploadError('network')), 'label_photo_upload_error_network');
  assert.equal(describe(new UploadError('http', 403)), 'label_photo_upload_error_expired');
  assert.equal(describe(new UploadError('http', 500)), 'label_upload_error_server');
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
  const sinTipo = { ...file, name: 'IMG_0001.JPG', type: '' };
  const { calls, caught } = await run(async () => ok, sinTipo);
  assert.equal(caught, undefined);
  assert.deepEqual(calls[0][1].headers, { 'Content-Type': 'image/jpeg' });
});

test('archivo sin type y extensión desconocida: error "type", sin leer ni llamar a fetch', async () => {
  const raro = { ...file, name: 'raro.xyz', type: '' };
  const { calls, sleeps, caught } = await run(async () => ok, raro);
  assert.ok(caught instanceof UploadError);
  assert.equal(caught.code, 'type');
  assert.equal(calls.length, 0);
  assert.deepEqual(sleeps, []);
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
  assert.equal(
    uploadErrorKey(new UploadError('read'), { online: true }),
    'label_upload_error_unreadable'
  );
  assert.equal(
    uploadErrorKey(new UploadError('read'), { online: false }),
    'label_upload_error_unreadable'
  );
});
