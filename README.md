<h1 align="center">YALCSB</h1>
<p align="center"><b>Yet Another Lightweight and Cool Status Bar</b><br>v1.0.00 for Windows</p>

![YALCSB](docs/assets/readme/yalcsb-hero.png)

Hey! YALCSB is a status bar for Windows. It sits at the edge of your screen and keeps the things you check all day within one click: your apps, search, volume, memory, CPU, weather, the clock and so on.

> **This is a fork of [YASB](https://github.com/amnweb/yasb)** (Yet Another Status Bar) by AmN and its contributors.
> Most of the hard work here is theirs. YALCSB is a separate project, not affiliated with YASB,
> so please don't send them bug reports about it.

## What's new compared to YASB

**See what's eating your RAM.** Open the memory or CPU popup, click the little arrow, and a panel slides out with the top processes. Apps like Chrome fold into one row that you can expand. Hover over anything and you get a Kill button.

![Process panel](docs/assets/readme/yalcsb-process-panel.png)

**Set it up without editing YAML.** A setup wizard walks you through the widgets, fonts and features on first launch. Later, use **Settings** in the tray menu.

**And a few smaller things:**

- Universal search in Quick Launch, for files as well as apps
- Icons in the menus
- Blur behind or acrylic, whichever you like
- Open at log on, with one checkbox
- Lighter on CPU and memory
- A new icon and a new default look

## Getting started

You'll need Windows 10 or 11 and Python 3.14 on the uncompiled version only.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python src\main.py
```

The setup wizard opens the first time you run it. If you'd like an `.exe` and installer, have a look at `src/build.py`.

## Coming from YASB?

YALCSB has its own config folder, `~/.config/yalcsb`, so your YASB setup stays as it is.
To bring it with you, copy your `config.yaml` and `styles.css` across. The old `yasb.` names still work.

Just don't run both at the same time. They share the system tray hook and will get in each other's way.

## Good to know

- YALCSB doesn't update itself. Pull the latest code when you want a new version.
- Each widget is explained in [the docs](docs/Home.md).
- Themes from the [YASB theme gallery](https://github.com/amnweb/yasb-themes) work here too.
- YASB Cloud is run by the YASB team, not by this fork.

## License and thanks

MIT, the same as YASB. See [LICENSE](LICENSE).

A big thank you to AmN and [everyone who has contributed to YASB](https://github.com/amnweb/yasb/graphs/contributors). YALCSB wouldn't exist without them.
