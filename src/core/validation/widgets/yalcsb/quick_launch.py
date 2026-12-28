from typing import Literal

from pydantic import Field

from core.validation.widgets.base_model import (
    CallbacksConfig,
    CustomBaseModel,
    KeybindingConfig,
)


class QuickLaunchPopupConfig(CustomBaseModel):
    width: int = 720
    height: int = 480
    blur: bool = True
    round_corners: bool = True
    round_corners_type: str = "normal"
    border_color: str = "System"
    dark_mode: bool = True


class QuickLaunchCallbacksConfig(CallbacksConfig):
    on_left: str = "toggle_quick_launch"
    on_middle: str = "do_nothing"
    on_right: str = "do_nothing"


class AppsProviderConfig(CustomBaseModel):
    enabled: bool = True
    prefix: str = "*"
    priority: int = 0
    show_recent: bool = True
    max_recent: int = 10
    show_description: bool = True


class CalculatorProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "="
    priority: int = 0


class WebSearchEngineConfig(CustomBaseModel):
    engine: str
    name: str
    url: str
    icon: str = ""
    description: str = "Search the web"


class WebSearchProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "?"
    priority: int = 0
    engine: str = "google"
    custom_engines: list[WebSearchEngineConfig] = []
    remove_engines: list[str] = []


class SystemCommandsProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = ">"
    priority: int = 0


class SettingsProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "@"
    priority: int = 0


class KillProcessProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "!"
    priority: int = 0


class FileSearchProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "/"
    priority: int = 0
    backend: Literal["auto", "everything", "index", "disk"] = "auto"
    show_path: bool = True
    show_preview: bool = False


class UniversalSearchProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "*"
    priority: int = 1  # after apps (priority 0)
    # native = built-in index, no Everything needed; auto = Everything if it is running, else the built-in index
    backend: Literal["auto", "native", "everything", "index", "disk"] = "auto"
    show_path: bool = True
    show_preview: bool = False
    show_headers: bool = True
    hide_app_duplicates: bool = True
    min_chars: int = Field(default=2, ge=1, le=10)
    per_kind: int = Field(default=6, ge=1, le=50)
    # built-in index settings (backend: native, or auto without Everything)
    index_paths: list[str] = ["~", "%ProgramData%", "%ProgramFiles%", "%ProgramFiles(x86)%"]  # "drives" = all fixed drives
    index_exclude: list[str] = [
        "$recycle.bin",
        "system volume information",
        "$windows.~bt",
        "$windows.~ws",
        "node_modules",
        ".git",
        "__pycache__",
    ]
    index_rescan_minutes: int = Field(default=30, ge=0, le=1440)  # 0 = never rescan, rely on live changes
    index_watch: bool = True  # apply file create/delete/rename immediately
    # gather file changes for this many ms and apply them together (0 = apply each change as it comes)
    index_event_delay_ms: int = Field(default=500, ge=0, le=5000)
    order: list[Literal["shortcuts", "programs", "files", "icons", "other"]] = [
        "shortcuts",
        "programs",
        "files",
        "icons",
        "other",
    ]


class BinanceProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "crypto"
    priority: int = 0
    pairs: list[str] = ["BTC/USDT"]
    round: int = 2
    open_url: bool = False
    domain: str = "api-gcp.binance.com"


class CurrencyProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "$"
    priority: int = 0


class BookmarksProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "*"
    priority: int = 0
    browser: str = "all"
    profile: str = "Default"


class UnitConverterProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "~"
    priority: int = 0


class EmojiProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = ":"
    priority: int = 0


class SnippetsProviderConfig(CustomBaseModel):
    enabled: bool = True
    prefix: str = ";"
    priority: int = 0
    type_delay: int = 200


class ColorProviderConfig(CustomBaseModel):
    enabled: bool = True
    prefix: str = "c:"
    priority: int = 0


class ClipboardHistoryProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "cb"
    priority: int = 0
    max_items: int = 30
    show_preview: bool = True


class PortViewerProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "pv"
    priority: int = 0
    tcp_listening_only: bool = True
    include_established: bool = False


class WorldClockProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "tz"
    priority: int = 0


class HackerNewsProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "hn"
    priority: int = 0
    cache_ttl: int = 300
    max_items: int = 30


class DevToolsProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "dev"
    priority: int = 0


class IpInfoProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "ip"
    priority: int = 0


class VSCodeProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "vsc"
    priority: int = 0
    state_storage_path: str = ""


class WindowSwitcherProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "win"
    priority: int = 0


class WindowsTerminalProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "wt"
    priority: int = 0


class GithubNotificationsProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "gh"
    priority: int = 0
    token: str = "env"


class WslProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "wsl"
    priority: int = 0
    show_online: bool = True


class SshProviderConfig(CustomBaseModel):
    enabled: bool = False
    prefix: str = "ssh"
    priority: int = 0
    ssh_config_path: str = ""


class QuickLaunchProvidersConfig(CustomBaseModel):
    apps: AppsProviderConfig = AppsProviderConfig()
    bookmarks: BookmarksProviderConfig = BookmarksProviderConfig()
    calculator: CalculatorProviderConfig = CalculatorProviderConfig()
    clipboard_history: ClipboardHistoryProviderConfig = ClipboardHistoryProviderConfig()
    color: ColorProviderConfig = ColorProviderConfig()
    binance: BinanceProviderConfig = BinanceProviderConfig()
    currency: CurrencyProviderConfig = CurrencyProviderConfig()
    dev_tools: DevToolsProviderConfig = DevToolsProviderConfig()
    emoji: EmojiProviderConfig = EmojiProviderConfig()
    file_search: FileSearchProviderConfig = FileSearchProviderConfig()
    github_notifications: GithubNotificationsProviderConfig = GithubNotificationsProviderConfig()
    hacker_news: HackerNewsProviderConfig = HackerNewsProviderConfig()
    ip_info: IpInfoProviderConfig = IpInfoProviderConfig()
    kill_process: KillProcessProviderConfig = KillProcessProviderConfig()
    port_viewer: PortViewerProviderConfig = PortViewerProviderConfig()
    settings: SettingsProviderConfig = SettingsProviderConfig()
    snippets: SnippetsProviderConfig = SnippetsProviderConfig()
    ssh: SshProviderConfig = SshProviderConfig()
    system_commands: SystemCommandsProviderConfig = SystemCommandsProviderConfig()
    unit_converter: UnitConverterProviderConfig = UnitConverterProviderConfig()
    universal_search: UniversalSearchProviderConfig = UniversalSearchProviderConfig()
    vscode: VSCodeProviderConfig = VSCodeProviderConfig()
    web_search: WebSearchProviderConfig = WebSearchProviderConfig()
    window_switcher: WindowSwitcherProviderConfig = WindowSwitcherProviderConfig()
    windows_terminal: WindowsTerminalProviderConfig = WindowsTerminalProviderConfig()
    world_clock: WorldClockProviderConfig = WorldClockProviderConfig()
    wsl: WslProviderConfig = WslProviderConfig()


class QuickLaunchConfig(CustomBaseModel):
    label: str = "\uf002"
    search_placeholder: str = "Search applications..."
    submit_icon: str = "\ue751"  # icon at the right of the search input; "name|glyph" uses an image from the icons folder
    remember_last_query: bool = False
    max_results: int = Field(default=50, ge=1, le=500)
    show_icons: bool = True
    icon_size: int = 32
    home_page: bool = False
    compact_mode: bool = False
    compact_text: bool = False
    providers: QuickLaunchProvidersConfig = QuickLaunchProvidersConfig()
    popup: QuickLaunchPopupConfig = QuickLaunchPopupConfig()
    keybindings: list[KeybindingConfig] = []
    callbacks: QuickLaunchCallbacksConfig = QuickLaunchCallbacksConfig()
