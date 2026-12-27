/** Shrink a camera photo in the browser before it is sent, so it uploads quickly on a mobile connection. */
export async function fileToJpegDataUrl(file: File, maxSide = 960, quality = 0.86): Promise<string> {
  if (!file.type.startsWith("image/")) throw new Error("Please choose a photo (JPG or PNG).");
  let source: ImageBitmap | HTMLImageElement;
  let width: number;
  let height: number;
  try {
    // "from-image" turns phone photos the right way up.
    source = await createImageBitmap(file, { imageOrientation: "from-image" });
    width = source.width;
    height = source.height;
  } catch {
    const url = URL.createObjectURL(file);
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      source = img;
      width = img.naturalWidth;
      height = img.naturalHeight;
    } catch {
      throw new Error("That file could not be opened as a photo.");
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  const scale = Math.min(1, maxSide / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser cannot prepare the photo.");
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  if ("close" in source) source.close();
  let result = canvas.toDataURL("image/jpeg", quality);
  for (let q = quality; result.length > 1_400_000 && q > 0.4; q -= 0.12) {
    result = canvas.toDataURL("image/jpeg", q);
  }
  return result;
}
