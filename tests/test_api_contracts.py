import pytest

from thread_tui.api.base import (
    VERIFIED_READ_CAPABILITIES,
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
    }
    for capability in VERIFIED_READ_CAPABILITIES:
        assert require_capability(VERIFIED_READ_CAPABILITIES, capability).name == capability


def test_replies_capability_declares_read_replies_scope() -> None:
    assert VERIFIED_READ_CAPABILITIES["post_replies"].required_scopes == (
        "threads_basic",
        "threads_read_replies",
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
