import test from 'node:test';
import assert from 'node:assert/strict';

// Ejecutar con: node --test src/utils/image-compress.test.js
/* eslint-disable import/extensions */
import { jpegName, fitWithin, compressReceiptImage } from './image-compress.js';

test('fitWithin reduce el lado mayor y conserva la proporción', () => {
  assert.deepEqual(fitWithin(4000, 3000, 2000), { width: 2000, height: 1500 });
  assert.deepEqual(fitWithin(1170, 2532, 2000), { width: 924, height: 2000 });
});

test('fitWithin no agranda una imagen pequeña', () => {
  assert.deepEqual(fitWithin(800, 600, 2000), { width: 800, height: 600 });
});

test('jpegName cambia la extensión a .jpg', () => {
  assert.equal(jpegName('IMG_9737.png'), 'IMG_9737.jpg');
  assert.equal(jpegName('mi.captura.v2.PNG'), 'mi.captura.v2.jpg');
  assert.equal(jpegName('sin-extension'), 'sin-extension.jpg');
});

test('un archivo liviano o que no es imagen se devuelve igual', async () => {
  const small = { name: 'a.png', type: 'image/png', size: 1000 };
  assert.equal(await compressReceiptImage(small), small);
  const gif = { name: 'a.gif', type: 'image/gif', size: 20_000_000 };
  assert.equal(await compressReceiptImage(gif), gif);
});

test('si el navegador no puede decodificar, se devuelve el original', async () => {
  const big = { name: 'a.png', type: 'image/png', size: 20_000_000 };
  assert.equal(await compressReceiptImage(big), big); // createImageBitmap no existe en node
});
