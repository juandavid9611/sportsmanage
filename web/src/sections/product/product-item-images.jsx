import { useMemo } from 'react';
import Autoplay from 'embla-carousel-autoplay';

import Box from '@mui/material/Box';

import { Image } from 'src/components/image';
import { Carousel, useCarousel, CarouselDotButtons } from 'src/components/carousel';

// ----------------------------------------------------------------------
// Imágenes de un producto en la tarjeta de la tienda: con varias fotos van pasando solas (vista previa);
// se pausan con el mouse encima y se pueden cambiar con los puntos. Con una sola foto, imagen fija.

// Cada tarjeta arranca con un retraso distinto para que no cambien todas a la vez.
function delayFor(seed) {
  let hash = 0;
  for (let i = 0; i < String(seed).length; i += 1)
    hash = (hash * 31 + String(seed).charCodeAt(i)) % 997;
  return 2800 + (hash % 1200);
}

export function productImageList(product) {
  const list = [product?.coverUrl, ...(product?.images || [])].filter(Boolean);
  return list.filter((src, index) => list.indexOf(src) === index);
}

export function ProductItemImages({ product, sx }) {
  const images = useMemo(() => productImageList(product), [product]);

  if (images.length <= 1) {
    return (
      <Image alt={product?.name} src={images[0]} ratio="1/1" sx={{ borderRadius: 1.5, ...sx }} />
    );
  }

  return <AutoCarousel images={images} name={product?.name} seed={product?.id} sx={sx} />;
}

function AutoCarousel({ images, name, seed, sx }) {
  const carousel = useCarousel({ loop: true }, [
    Autoplay({
      playOnInit: true,
      delay: delayFor(seed),
      stopOnInteraction: false,
      stopOnMouseEnter: true,
    }),
  ]);

  return (
    <Box sx={{ position: 'relative', borderRadius: 1.5, overflow: 'hidden', ...sx }}>
      <Carousel carousel={carousel}>
        {images.map((src) => (
          <Image key={src} alt={name} src={src} ratio="1/1" />
        ))}
      </Carousel>

      <CarouselDotButtons
        scrollSnaps={carousel.dots.scrollSnaps}
        selectedIndex={carousel.dots.selectedIndex}
        onClickDot={carousel.dots.onClickDot}
        sx={{
          left: 0,
          right: 0,
          bottom: 8,
          zIndex: 9,
          position: 'absolute',
          justifyContent: 'center',
          color: 'common.white',
        }}
      />
    </Box>
  );
}
