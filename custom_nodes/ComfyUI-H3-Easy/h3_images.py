from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError


IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".jfif", ".jpe", ".webp", ".bmp",
    ".gif", ".tif", ".tiff", ".avif", ".heic", ".heif",
}


def save_uploaded_image(source, target: Path) -> None:
    try:
        with Image.open(source) as image:
            image.seek(0)
            converted = ImageOps.exif_transpose(image)
            converted.load()
            if converted.mode not in {"RGB", "RGBA"}:
                converted = converted.convert("RGBA" if "A" in converted.getbands() or "transparency" in converted.info else "RGB")
            converted.save(target, format="PNG")
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        target.unlink(missing_ok=True)
        raise ValueError(f"图片无法解析或当前环境不支持该格式: {exc}") from exc
