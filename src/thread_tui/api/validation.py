from collections.abc import Sequence
from urllib.parse import urlsplit

from thread_tui.api.errors import ValidationError
from thread_tui.api.models import MediaAsset

MAX_TEXT_POST_UTF8_BYTES = 500
MAX_CAROUSEL_ITEMS = 20


def text_post_size(text: str) -> int:
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValidationError("Post text contains invalid Unicode.") from exc


def validate_text_post(text: str) -> int:
    if not text.strip():
        raise ValidationError("Post text must not be empty.")
    size = text_post_size(text)
    if size > MAX_TEXT_POST_UTF8_BYTES:
        raise ValidationError(
            f"Post text exceeds the {MAX_TEXT_POST_UTF8_BYTES}-byte Threads limit."
        )
    return size


def validate_media_id(media_id: str) -> str:
    value = media_id.strip()
    if not value.isascii() or not value.isdigit():
        raise ValidationError("The requested Threads media ID is invalid.")
    return value


def validate_search(
    query: str,
    search_type: str,
    search_mode: str,
    media_type: str | None,
) -> tuple[str, str, str, str | None]:
    value = query.strip()
    if not value:
        raise ValidationError("Search query must not be empty.")
    if search_type not in {"TOP", "RECENT"}:
        raise ValidationError("Search type must be TOP or RECENT.")
    if search_mode not in {"KEYWORD", "TAG"}:
        raise ValidationError("Search mode must be KEYWORD or TAG.")
    if media_type is not None and media_type not in {"TEXT", "IMAGE", "VIDEO"}:
        raise ValidationError("Search media type must be TEXT, IMAGE, or VIDEO.")
    return value, search_type, search_mode, media_type


def validate_username(username: str) -> str:
    value = username.strip()
    if value.startswith("@"):
        value = value[1:]
    if not value or any(character.isspace() for character in value) or "@" in value:
        raise ValidationError("Enter one exact Threads username, without spaces.")
    return value


def validate_media_assets(
    text: str,
    assets: Sequence[MediaAsset],
) -> tuple[MediaAsset, ...]:
    if not assets:
        raise ValidationError("Select at least one image or video URL.")
    if len(assets) > MAX_CAROUSEL_ITEMS:
        raise ValidationError(f"A carousel cannot contain more than {MAX_CAROUSEL_ITEMS} items.")
    if text.strip():
        validate_text_post(text)
    validated_assets: list[MediaAsset] = []
    for asset in assets:
        if asset.media_type not in {"IMAGE", "VIDEO"}:
            raise ValidationError("Media items must be images or videos.")
        validated_assets.append(
            MediaAsset(
                media_type=asset.media_type,
                url=validate_public_media_url(asset.url),
            )
        )
    return tuple(validated_assets)


def validate_public_media_url(url: str) -> str:
    value = url.strip()
    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise ValidationError("Media must use a publicly accessible HTTPS URL.") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or any(character.isspace() or ord(character) < 32 for character in value)
    ):
        raise ValidationError(
            "Media must use a publicly accessible HTTPS URL; local file uploads are not supported."
        )
    return value


def validate_page_limit(limit: int) -> int:
    if isinstance(limit, bool) or not 0 <= limit <= 100:
        raise ValidationError("Page limit must be between 0 and 100.")
    return limit
