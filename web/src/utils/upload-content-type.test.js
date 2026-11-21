import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: yarn test (o node --test src/utils/upload-content-type.test.js)
/* eslint-disable import/extensions */
import { UploadError } from './upload-errors.js';
import {
  isHeicFile,
  contentTypeFor,
  RECEIPT_ACCEPT,
  assertReceiptFile,
} from './upload-content-type.js';

test('si el archivo trae type, se respeta tal cual', () => {
  assert.equal(contentTypeFor({ name: 'a.jpg', type: 'image/jpeg' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'a.png', type: 'image/webp' }), 'image/webp');
});

test('type vacío (iPhone): se deduce de la extensión, sin importar mayúsculas', () => {
  assert.equal(contentTypeFor({ name: 'foto.JPG', type: '' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'foto.jpeg', type: '' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'captura.png', type: '' }), 'image/png');
  assert.equal(contentTypeFor({ name: 'recibo.pdf' }), 'application/pdf');
});

test('usa la última extensión de nombres con varios puntos', () => {
  assert.equal(contentTypeFor({ name: '20260101-mi.foto.v2.PNG', type: '' }), 'image/png');
});

test('extensión desconocida o sin extensión: se rechaza con UploadError "type"', () => {
  ['raro.xyz', 'sinextension', 'IMG_0001.HEIC', ''].forEach((name) => {
    assert.throws(
      () => contentTypeFor({ name, type: '' }),
      (error) => error instanceof UploadError && error.code === 'type'
    );
  });
  assert.throws(() => contentTypeFor(undefined), UploadError);
});

test('isHeicFile detecta HEIC/HEIF por type o por extensión', () => {
  assert.equal(isHeicFile({ name: 'a.jpg', type: 'image/heic' }), true);
  assert.equal(isHeicFile({ name: 'a.jpg', type: 'IMAGE/HEIF' }), true);
  assert.equal(isHeicFile({ name: 'IMG_1.HEIC', type: '' }), true);
  assert.equal(isHeicFile({ name: 'a.heif' }), true);
  assert.equal(isHeicFile({ name: 'a.jpg', type: 'image/jpeg' }), false);
});

test('assertReceiptFile: un HEIC falla con UploadError "heic"; el resto pasa', () => {
  assert.throws(
    () => assertReceiptFile({ name: 'a.heic', type: 'image/heic' }),
    (error) => error instanceof UploadError && error.code === 'heic'
  );
  assert.doesNotThrow(() => assertReceiptFile({ name: 'a.jpg', type: 'image/jpeg' }));
});

test('RECEIPT_ACCEPT no incluye HEIC/HEIF', () => {
  const everything = JSON.stringify(RECEIPT_ACCEPT).toLowerCase();
  assert.ok(!everything.includes('heic') && !everything.includes('heif'));
  assert.ok(!Object.keys(RECEIPT_ACCEPT).some((type) => type.endsWith('/*')));
});
