import pytest

from thread_tui.api.base import (
    CREATE_REPLY_CAPABILITY,
    DELETE_POST_CAPABILITY,
    INSIGHTS_CAPABILITY,
    MEDIA_PUBLISH_CAPABILITY,
    PROFILE_DISCOVERY_CAPABILITY,
    REPLY_MODERATION_CAPABILITY,
    REPOST_CAPABILITY,
    SEARCH_CAPABILITY,
    TEXT_PUBLISH_CAPABILITY,
    VERIFIED_READ_CAPABILITIES,
    VERIFIED_WRITE_CAPABILITIES,
    CapabilitySpec,
    CapabilityStatus,
    require_capability,
)
from thread_tui.api.errors import CapabilityNotSupported


def test_verified_read_capabilities_are_implemented() -> None:
    assert set(VERIFIED_READ_CAPABILITIES) == {
        "current_profile",
        "own_posts",
        "post_detail",
        "post_replies",
        "search",
        "profile_discovery",
        "insights",
        "reply_moderation",
    }
    for capability in VERIFIED_READ_CAPABILITIES:
        assert require_capability(VERIFIED_READ_CAPABILITIES, capability).name == capability


def test_replies_capability_declares_read_replies_scope() -> None:
    assert VERIFIED_READ_CAPABILITIES["post_replies"].required_scopes == (
        "threads_basic",
        "threads_read_replies",
    )
    assert SEARCH_CAPABILITY.required_scopes == ("threads_basic", "threads_keyword_search")
    assert PROFILE_DISCOVERY_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_profile_discovery",
    )
    assert INSIGHTS_CAPABILITY.required_scopes == ("threads_basic", "threads_manage_insights")
    assert REPLY_MODERATION_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_manage_replies",
    )


def test_write_capabilities_declare_verified_scopes() -> None:
    assert set(VERIFIED_WRITE_CAPABILITIES) == {
        "text_publish",
        "create_reply",
        "repost",
        "delete_post",
        "media_publish",
        "reply_moderation",
    }
    for capability in VERIFIED_WRITE_CAPABILITIES:
        assert require_capability(VERIFIED_WRITE_CAPABILITIES, capability).name == capability
    assert TEXT_PUBLISH_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_content_publish",
    )
    assert CREATE_REPLY_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_content_publish",
        "threads_manage_replies",
    )
    assert REPOST_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_content_publish",
    )
    assert DELETE_POST_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_delete",
    )
    assert MEDIA_PUBLISH_CAPABILITY.required_scopes == (
        "threads_basic",
        "threads_content_publish",
    )


def test_only_implemented_capabilities_pass_gate() -> None:
    capability = CapabilitySpec(
        name="test",
        endpoint="GET /test",
        http_method="GET",
        required_scopes=("threads_basic",),
        documentation_url="https://developers.facebook.com/",
        status=CapabilityStatus.IMPLEMENTED,
        limitation="",
    )

    assert require_capability({"test": capability}, "test") == capability
    with pytest.raises(CapabilityNotSupported):
        require_capability({}, "missing")
