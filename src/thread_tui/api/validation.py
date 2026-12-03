from thread_tui.api.errors import ValidationError

MAX_TEXT_POST_UTF8_BYTES = 500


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
