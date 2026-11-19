import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: yarn test (o node --test src/utils/upload-content-type.test.js)
/* eslint-disable import/extensions */
import { contentTypeFor } from './upload-content-type.js';

test('si el archivo trae type, se respeta tal cual', () => {
  assert.equal(contentTypeFor({ name: 'a.jpg', type: 'image/jpeg' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'a.png', type: 'image/webp' }), 'image/webp');
});

test('type vacío (iPhone): se deduce de la extensión, sin importar mayúsculas', () => {
  assert.equal(contentTypeFor({ name: 'IMG_0001.HEIC', type: '' }), 'image/heic');
  assert.equal(contentTypeFor({ name: 'foto.heif', type: '' }), 'image/heif');
  assert.equal(contentTypeFor({ name: 'foto.JPG', type: '' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'foto.jpeg', type: '' }), 'image/jpeg');
  assert.equal(contentTypeFor({ name: 'captura.png', type: '' }), 'image/png');
  assert.equal(contentTypeFor({ name: 'recibo.pdf' }), 'application/pdf');
});

test('usa la última extensión de nombres con varios puntos', () => {
  assert.equal(contentTypeFor({ name: '20260101-mi.foto.v2.heic', type: '' }), 'image/heic');
});

test('extensión desconocida o sin extensión: application/octet-stream', () => {
  assert.equal(contentTypeFor({ name: 'raro.xyz', type: '' }), 'application/octet-stream');
  assert.equal(contentTypeFor({ name: 'sinextension', type: '' }), 'application/octet-stream');
});
