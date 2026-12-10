"""Apply the shared identity for test ZIPs, not source or production packages."""
from typing import Any

TEST_DISPLAY_NAME = 'Mobilerun (Test)'


def brand_test_manifest(manifest: dict[str, Any], *, claude: bool = False) -> str:
    """Set the test identity in place and return the artwork's archive path."""
    manifest['name'] = 'mobilerun-test'
    if claude:
        icon = 'assets/icon.png'
        manifest.update(displayName=TEST_DISPLAY_NAME, icon=icon)
        return icon
    logo = 'assets/logo.svg'
    manifest['extensions']['com.openai']['interface'].update(
        displayName=TEST_DISPLAY_NAME, logo=f'./{logo}', composerIcon=f'./{logo}',
    )
    return logo
