# YALCSB dependencies

Taken from `pyproject.toml` and the source at commit `9585721`.

## Requirements
- Windows 10 or 11
- Python 3.14 or newer
- Git (needed to install `qt-css-engine`)

## Install
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .                 # run the app
pip install -e ".[dev]"          # development, tests and packaging
```

## Runtime packages
| Package | Version |
|---|---|
| `ruamel.yaml` | not pinned |
| `pyqt6` | 6.10.2 |
| `pydantic` | 2.14.1 |
| `certifi` | 2026.11.20 |
| `humanize` | 4.16.0 |
| `pyyaml` | 6.0.3 |
| `holidays` | 0.107 |
| `watchdog` | 6.0.0 |
| `pycaw` | 20260927 |
| `pillow` | 13.0.0 |
| `qasync` | 0.28.0 |
| `comtypes` | 1.4.17 |
| `python-dotenv` | 1.2.4 |
| `tzdata` | 2026.5 |
| `qt-css-engine` | git+https://github.com/Video-Nomad/qt-css-engine@dev |

## Windows Runtime packages (23)
| Package | Version |
|---|---|
| `winrt.windows.foundation` | 3.2.1 |
| `winrt.windows.foundation.collections` | 3.2.1 |
| `winrt.windows.data.xml.dom` | 3.2.1 |
| `winrt.windows.media` | 3.2.1 |
| `winrt.windows.media.control` | 3.2.1 |
| `winrt.windows.management.deployment` | 3.2.1 |
| `winrt.windows.applicationmodel` | 3.2.1 |
| `winrt.windows.applicationmodel.core` | 3.2.1 |
| `winrt.windows.applicationmodel.datatransfer` | 3.2.1 |
| `winrt.windows.networking` | 3.2.1 |
| `winrt.windows.networking.connectivity` | 3.2.1 |
| `winrt.windows.storage` | 3.2.1 |
| `winrt.windows.storage.streams` | 3.2.1 |
| `winrt.windows.ui` | 3.2.1 |
| `winrt.windows.ui.notifications` | 3.2.1 |
| `winrt.windows.ui.notifications.management` | 3.2.1 |
| `winrt.windows.devices.bluetooth` | 3.2.1 |
| `winrt.windows.devices.display` | 3.2.1 |
| `winrt.windows.devices.enumeration` | 3.2.1 |
| `winrt.windows.devices.radios` | 3.2.1 |
| `winrt.windows.devices.wifi` | 3.2.1 |
| `winrt.windows.security.credentials` | 3.2.1 |
| `winrt.windows.ui.viewmanagement` | 3.2.1 |

## Test
| Package | Version |
|---|---|
| `pytest` | 9.1.1 |

## Packaging
| Package | Version |
|---|---|
| `cx-freeze` | 8.6.4 |

## Development
`dev` also installs the test and packaging packages.

| Package | Version |
|---|---|
| `pre-commit` | not pinned |
| `ruff` | 0.17.6 |
| `pyright` | 1.1.414 |
| `pyqt6-stubs` | 20250824 |
| `pycaw-stubs` | 20260927.20261008 |
| `types-pillow` | 10.2.0.20240822 |

## Build backend
- `hatchling`

## Fonts
- Segoe Fluent Icons (included in Windows 11; install manually on Windows 10)
- JetBrainsMono Nerd Font
- Plus Jakarta Sans (named in the default styles)

## Rebuilding the tray hook DLL (optional)
- CMake 3.15 or newer
- MSVC with x64 and ARM64 build tools

Prebuilt tray hook and Everything search DLLs are included in the repository.

## Needed only for certain features
komorebi, GlazeWM, cava, LibreHardwareMonitor, winget or Scoop, WSL, Windows Terminal, Codex CLI
