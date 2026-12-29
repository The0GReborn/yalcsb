# YALCSB

<p align="center">
  <b>Yet Another Lightweight and Cool Status Bar</b><br>
  v1.0.00 for Windows
</p>

![YALCSB](docs/assets/readme/yalcsb-hero.png)

Hey! YALCSB is a lightweight, customizable status bar for Windows, built as a continuation of YASB 2 (now maintained as an LTS-based fork).

Designed with lower-end computers in mind, YALCSB focuses on minimising CPU and memory usage while retaining the flexibility of CSS styling and a familiar widget-based experience.

It sits at the edge of your screen, keeping your applications, search, system statistics, weather, clock and other useful tools just one click away.

> **This is a fork of [YASB](https://github.com/amnweb/yasb)** (Yet Another Status Bar) by AmN and its contributors.  
> Most of the hard work here is theirs. YALCSB is a separate project, not affiliated with YASB, so please don't send them bug reports about it.

## What's new compared to YASB

**YALCSB** comes with quite a few improvements and new QoL features over the original YASB. Here's a little taste of what you'll find!

- A new icon and a new default look.
- A submenu in the RAM and CPU widgets that allows you to see the top RAM- or CPU-consuming processes.
- Universal search in Quick Launch for files (like images, documents and scripts), folders, as well as apps (inspired by Everything by VoidTools), opened with `Alt + Space`.
- Support for custom icons in menus, so you may never forget what a shortcut leads to.
- Standard Blur behind support, with an option to switch back to acrylic.
- An option to start YALCSB at logon (accessible through the right-click menu of the system tray icon).
- Significantly reduced CPU and memory consumption compared to the original YASB 2.
- And much more, with additional features planned for the future!

## Getting started

**You'll need Windows 10 or 11 and Python 3.14 for the uncompiled version**

### With the compiled installer

- Download the YALCSB installer from the [GitHub Releases](https://github.com/The0GReborn/yalcsb/releases) and follow the steps.
- After finishing the installation, open YALCSB for the first time and the Setup will start.
- Download the required fonts and dependencies, and finish the setup with your own settings.
- The setup will then prompt you to run YALCSB, and you're all set!

### With the uncompiled version

- You'll first need to set up a virtual environment in the main folder.
- For more information about YALCSB dependencies, see [Dependencies](docs/dependencies.md).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python src\main.py
```

- After that, the setup wizard will open, and you can follow the same steps as before.

## Screenshots

### Default Appearance

![Default Appearance](docs/assets/readme/Default.png)

### Quick Launch

![Quick Launch](docs/assets/readme/Quick-Launch.png)

### Process Manager - Memory

![Process Manager](docs/assets/readme/yalcsb-process-panel.png)

## Coming from YASB?

YALCSB has its own config folder, `~/.config/yalcsb`, so your YASB setup stays as it is.

To bring it with you, copy your `config.yaml` and `styles.css` across. The old `yasb.` names still work.

#### Caution

It's not recommended to run both YALCSB and YASB, or any other program that uses the system tray hook, together, as it may cause some unexpected behaviour.

## Good to know

- YALCSB doesn't update itself. Pull the latest code when you want a new version.
- Each widget is explained in [the docs](docs/Home.md).
- Themes from the [YASB theme gallery](https://github.com/amnweb/yasb-themes) don't currently work here, and their compatibility is a work in progress.
- YASB Cloud is run by the YASB team, not by this fork.

## License and thanks

MIT, the same as YASB. See [LICENSE](LICENSE).

A big thank you to AmN and [everyone who has contributed to YASB](https://github.com/amnweb/yasb/graphs/contributors). YALCSB wouldn't exist without them.
