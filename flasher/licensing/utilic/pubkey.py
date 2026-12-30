"""Public verification keys for a separately configured installation."""
import os

PUBLIC_KEY_HEX = os.getenv("UTI_LICENSE_PUBLIC_KEY", "")
TOKEN_PUBLIC_HEX = os.getenv("UTI_TOKEN_PUBLIC_KEY", "")
RELEASE_PUBLIC_HEX = os.getenv("UTI_RELEASE_PUBLIC_KEY", "")
