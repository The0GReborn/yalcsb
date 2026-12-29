import datetime
import os

from cx_Freeze import Executable, setup  # pyright: ignore[reportUnknownVariableType, reportMissingTypeStubs]
from cx_Freeze.command.bdist_msi import add_data, bdist_msi  # pyright: ignore

from core.utils.system import detect_architecture
from settings import APP_ID, BUILD_VERSION, RELEASE_CHANNEL

icon_ico = "assets/images/app_icon.ico"
icon_png = "assets/images/app_icon.png"

if RELEASE_CHANNEL != "stable":
    if os.path.exists("assets/images/app_icon_preview.ico"):
        icon_ico = "assets/images/app_icon_preview.ico"
    if os.path.exists("assets/images/app_icon_preview.png"):
        icon_png = "assets/images/app_icon_preview.png"

arch_info = detect_architecture()
if not arch_info:
    raise RuntimeError("Unsupported or undetected architecture. Cannot build MSI package.")

display_arch, msi_arch_suffix = arch_info

hook_dll_name = "YASBTrayHook_arm64.dll" if display_arch == "ARM64" else "YASBTrayHook.dll"
everything_dll_name = "EverythingARM64.dll" if display_arch == "ARM64" else "Everything64.dll"

build_options = {
    "packages": [
        "core.widgets.yalcsb",
        "core.widgets.komorebi",
        "core.widgets.glazewm",
    ],
    "constants": [f"ARCHITECTURE='{display_arch}'"],
    "silent_level": 1,
    "silent": True,
    "excludes": ["PySide6", "pydoc_data", "email", "tkinter", "PyQt5", "PySide2", "unittest"],
    "bin_excludes": ["Qt6Pdf.dll", "_avif.cp314-win_amd64.pyd"],
    "zip_exclude_packages": [],
    "zip_include_packages": ["*"],
    "no_compress": True,
    "zip_filename": "library.zip",
    "build_exe": "dist",
    "include_msvcr": True,
    "includes": [
        "holidays.countries",
        "winrt.windows.applicationmodel",
    ],
    "optimize": 1,
    "include_files": [
        (icon_png, "assets/images/app_icon.png"),
        ("assets/images/app_transparent.png", "assets/images/app_transparent.png"),
        ("assets/images/media.png", "assets/images/media.png"),
        ("assets/icons", "assets/icons"),
        ("assets/sound/notification01.wav", "assets/sound/notification01.wav"),
        ("assets/sound/notification02.wav", "assets/sound/notification02.wav"),
        (f"core/widgets/services/quick_launch/providers/resources/{everything_dll_name}", f"lib/{everything_dll_name}"),
        (f"core/widgets/services/systray/hook/{hook_dll_name}", f"lib/{hook_dll_name}"),
        ("core/widgets/services/quick_launch/providers/resources/emoji.json", "lib/emoji.json"),
    ],
}

def write_license_rtf():
    """The installer's license page needs RTF, so convert LICENSE."""
    with open("../LICENSE", encoding="utf-8") as f:
        text = f.read()
    text = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    body = "".join(c if ord(c) < 128 else f"\\u{ord(c)}?" for c in text).replace("\n", "\\par\n")
    os.makedirs("build", exist_ok=True)
    with open("build/license.rtf", "w", encoding="ascii") as f:
        f.write("{\\rtf1\\ansi{\\fonttbl{\\f0 Segoe UI;}}\\f0\\fs18 " + body + "}")
    return "build/license.rtf"


class InstallerWithLogo(bdist_msi):
    """Adds the YALCSB icon and an "Open YALCSB" checkbox to the last screen."""

    def add_exit_dialog(self):
        super().add_exit_dialog()
        self.run_sql(
            "UPDATE `Control` SET `Text`='Open YALCSB' WHERE `Dialog_`='ExitDialog' AND `Control`='LaunchOnFinish'"
        )
        # Replace the launch event so it can't fire after an uninstall
        self.run_sql("DELETE FROM `ControlEvent` WHERE `Dialog_`='ExitDialog' AND `Event`='DoAction'")
        add_data(
            self.db,
            "ControlEvent",
            [("ExitDialog", "Finish", "DoAction", "VSDCA_Launch", 'LAUNCHAPP=1 AND MaintenanceForm_Action<>"Remove"', 0)],
        )
        # Visible, fixed size, 48px icon
        icon_style = 0x00000001 | 0x00100000 | 0x00600000
        add_data(
            self.db,
            "Control",
            [("ExitDialog", "Logo", "Icon", 167, 80, 36, 36, icon_style, None, "AppLogo", None, None)],
        )

    def run_sql(self, query):
        view = self.db.OpenView(query)
        view.Execute(None)
        view.Close()


directory_table = [
    ("ProgramMenuFolder", "TARGETDIR", "."),
    ("MyProgramMenu", "ProgramMenuFolder", "."),
]

msi_data = {
    "Directory": directory_table,
    "ProgId": [
        ("Prog.Id", None, None, "A highly configurable Windows status bar", "IconId", None),
    ],
    "Icon": [
        ("IconId", icon_ico),
    ],
    "Binary": [
        ("AppLogo", icon_ico),
    ],
    "Registry": [
        ("AppUserModelId", -1, f"Software\\Classes\\AppUserModelId\\{APP_ID}", "DisplayName", "YALCSB", "TARGETDIR"),
        (
            "AppUserModelIdIcon",
            -1,
            f"Software\\Classes\\AppUserModelId\\{APP_ID}",
            "IconUri",
            "[TARGETDIR]assets\\images\\app_icon.png",
            "TARGETDIR",
        ),
        ("UriScheme", -1, "Software\\Classes\\yasb-themes", "", "URL:YALCSB Themes", "TARGETDIR"),
        ("UriSchemeFlag", -1, "Software\\Classes\\yasb-themes", "URL Protocol", "", "TARGETDIR"),
        (
            "UriSchemeCommand",
            -1,
            "Software\\Classes\\yasb-themes\\shell\\open\\command",
            "",
            '"[TARGETDIR]yalcsb_themes.exe" "%1"',
            "TARGETDIR",
        ),
    ],
}

bdist_msi_options = {
    "data": msi_data,
    "install_icon": icon_ico,
    "launch_on_finish": True,
    "license_file": write_license_rtf(),
    "upgrade_code": "{338ca451-d5bf-4f51-b993-76923686b6b1}",
    "add_to_path": True,
    "dist_dir": "dist/out",
    "initial_target_dir": r"[ProgramFiles64Folder]\YALCSB",
    "all_users": True,
    "skip_build": True,
    "output_name": f"yalcsb-{BUILD_VERSION if RELEASE_CHANNEL == 'stable' else 'preview'}-{msi_arch_suffix}.msi",
    "product_name": "YALCSB",
    "product_version": BUILD_VERSION,
    "summary_data": {
        "author": "AmN",
        "comments": "A highly configurable Windows status bar",
        "keywords": "windows; statusbar; ricing; customization; topbar; taskbar; yalcsb",
    },
}

executables = [
    Executable(
        "main.py",
        base="gui",
        icon=icon_ico,
        shortcut_name="YALCSB",
        shortcut_dir="MyProgramMenu",
        copyright=f"Copyright (C) {datetime.datetime.now().year} AmN",
        target_name="yalcsb",
    ),
    Executable(
        "core/ui/views/themes.py",
        base="gui",
        icon=icon_ico,
        copyright=f"Copyright (C) {datetime.datetime.now().year} AmN",
        target_name="yalcsb_themes",
    ),
    Executable(
        "cli.py",
        base="Console",
        copyright=f"Copyright (C) {datetime.datetime.now().year} AmN",
        target_name="yalcsbc",
    ),
    Executable(
        "core/cloud/app.py",
        base="gui",
        icon=icon_ico,
        copyright=f"Copyright (C) {datetime.datetime.now().year} AmN",
        target_name="yalcsb_cloud",
    ),
]

setup(
    name="YALCSB",
    version=BUILD_VERSION,
    author="AmN",
    description="YALCSB",
    executables=executables,
    cmdclass={"bdist_msi": InstallerWithLogo},
    options={
        "build_exe": build_options,
        "bdist_msi": bdist_msi_options,
    },
)
