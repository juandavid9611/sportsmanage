export async function uploadFileToS3(file, presignedUrl) {
  const res = await fetch(presignedUrl, {
    method: 'PUT',
    body: file,
    headers: {
      'Content-Type': file.type,
    },
  });
  // fetch solo rechaza por errores de red — un 403/500 de S3 llega como una
  // respuesta normal, así que hay que revisarla o "se subió" aunque no.
  if (!res.ok) {
    throw new Error(`S3 upload failed (${res.status})`);
  }
  return res;
}
