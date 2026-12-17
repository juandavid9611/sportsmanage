"""The gallery of a club match: photos and videos stored as the event's `media` list of S3 keys.

`media` is separate from `images` on purpose: the event form REPLACES `images` on every save, while the gallery only
appends one upload at a time and removes one item at a time, so neither can wipe the other's files."""
from typing import Any

MEDIA_FIELD = "media"
MAX_MEDIA_PER_EVENT = 300
MAX_FILES_PER_UPLOAD = 20

IMAGE_TYPES = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/webp": (".webp",),
    "image/gif": (".gif",),
}
VIDEO_TYPES = {
    "video/mp4": (".mp4", ".m4v"),
    "video/quicktime": (".mov",),
    "video/webm": (".webm",),
}
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = 500 * 1024 * 1024

_VIDEO_EXTENSIONS = tuple(ext for exts in VIDEO_TYPES.values() for ext in exts)


def media_kind(key: str) -> str:
    """"video" or "image", from the key's extension (the presign only lets these types in)."""
    return "video" if key.lower().endswith(_VIDEO_EXTENSIONS) else "image"


def media_view(key: str, url: str) -> dict[str, Any]:
    """One gallery item on the wire: the key (to delete it), its public URL and its kind."""
    return {"key": key, "url": url, "kind": media_kind(key)}


def check_media_file(file_name: str, content_type: str, size: int) -> None:
    """A file may be uploaded to a gallery: a known photo or video type, a matching extension and a size under the
    cap of its kind. Raises ValueError with the reason."""
    ctype = (content_type or "").lower()
    allowed = IMAGE_TYPES.get(ctype) or VIDEO_TYPES.get(ctype)
    if not allowed:
        raise ValueError(f"content_type must be one of {sorted(IMAGE_TYPES) + sorted(VIDEO_TYPES)}")
    if not (file_name or "").lower().endswith(allowed):
        raise ValueError("file_name extension does not match content_type")
    cap = MAX_VIDEO_BYTES if ctype in VIDEO_TYPES else MAX_IMAGE_BYTES
    if not (0 < size <= cap):
        raise ValueError(f"size must be between 1 and {cap} bytes")
