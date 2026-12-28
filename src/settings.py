import os
import sys

from core.utils.legacy_names import upgrade_environment

upgrade_environment()

# Application Metadata
BUILD_VERSION = "1.0.00"
CLI_VERSION = "1.0.00"
RELEASE_CHANNEL = "stable"
# Application Settings
APP_NAME = "YALCSB"
APP_NAME_FULL = "Yet Another Lightweight and Cool Status Bar"
APP_BAR_TITLE = "YalcsbBar"
APP_ID = "YALCSB.StatusBar"
IS_FROZEN = getattr(sys, "frozen", False)
SCRIPT_PATH = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
# URLs
GITHUB_URL = "https://github.com/amnweb/yasb"
GITHUB_WIKI_URL = "https://github.com/amnweb/yasb/wiki"
GITHUB_THEME_URL = "https://github.com/amnweb/yasb-themes"
WEBSITE_URL = "https://yasb.dev"
WEBSITE_DOCS_URL = "https://docs.yasb.dev/latest"
# Configuration Settings
DEFAULT_CONFIG_DIRECTORY = os.getenv("YALCSB_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config", "yalcsb")
DEFAULT_STYLES_FILENAME = "styles.css"
DEFAULT_CONFIG_FILENAME = "config.yaml"
DEFAULT_LOG_FILENAME = "yalcsb.log"
