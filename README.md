# Ping Tray Monitor

A lightweight network connectivity checker (Ping Monitor) that runs silently in the system tray / panel bar. This application provides real-time status of your connection to multiple servers through color-coded icon indicators.

**Icon Color Indicators:**
- 🟢 **Green (UP):** All target servers are successfully responding to ping requests without any significant packet loss.
- 🟠 **Orange (INTERMITTENT):** None of the targets are completely disconnected (RTO), but one or more targets are experiencing packet loss above the defined threshold (default: > 10%).
- 🔴 **Red (RTO):** At least one target server is experiencing Request Time Out (RTO) / 100% packet loss within the evaluation window (default: 60 seconds).
- ⚪ **Gray:** The application has just started and is collecting initial data.

---

## ⚙️ Configuration (`config.txt`)

The application loads its settings from the `config.txt` file, which **must be located in the same folder as the executable / script**.
If you edit this file while the application is running, you can apply the changes by **Right-Clicking** the tray icon and selecting **Reload config**.

Example `config.txt`:
```ini
targets = 8.8.8.8, 1.1.1.1, server.domain.com
ping_interval_sec = 1.0
ping_timeout_ms = 1000
loss_window_sec = 60
intermittent_loss_threshold = 0.10
icon_size = 64
config_reload_sec = 3
```

---

## 🪟 Windows Usage Guide

### Running Directly (Portable EXE)
You don't need to install Python on the client machine because a portable `.exe` build is available.

1. Open the `dist` folder.
2. Ensure the `config.txt` file is in the exact same folder as `PingTrayMonitor.exe`.
3. Double-click `PingTrayMonitor.exe` to run it. The icon will appear in the System Tray (bottom right corner of the taskbar).
4. You can create a Desktop Shortcut or place a shortcut in the Windows Startup folder (`shell:startup`) to run it automatically when Windows starts.

### Rebuilding / Running from Source Code (Python)
If you want to modify the `.py` code or rebuild the EXE:

1. Install Python 3.
2. Open Command Prompt (CMD) / Terminal.
3. Install dependencies:
   ```cmd
   pip install pystray Pillow pyinstaller
   ```
4. Run the script directly:
   ```cmd
   python ping_tray_monitor.py
   ```
5. Or package it back into an `.exe` (output will be in the `dist/` folder):
   ```cmd
   pyinstaller --onefile --windowed --name PingTrayMonitor ping_tray_monitor.py
   ```

*(Note: The Windows version deliberately uses the built-in `ping.exe` utility without spawning a visible CMD window. This approach is highly resistant to false-positive detections by Anti-Virus software and Windows Defender).*

---

## 🐧 Linux (Linux Mint/Ubuntu) Usage Guide

Linux requires the use of the **`ping_tray_monitor_linux.py`** script, which is specifically tailored to use GNU/Linux `ping` parameters (`-c` and `-W`) and removes Windows-specific creation flags.

### 1. Install System Dependencies
Linux (with a Desktop Environment) requires the appindicator package for the tray icon (Pystray) to work properly. Open your terminal and run:

```bash
sudo apt update
sudo apt install python3-pip python3-gi gir1.2-appindicator3-0.1
```

### 2. Install Python Libraries

```bash
pip3 install pystray Pillow
```
*(Use the `--break-system-packages` flag after Pillow if your system rejects the installation due to PEP 668 policies on newer Python 3.11+ versions).*

### 3. Running the Application
Place the script and `config.txt` inside the same folder.

```bash
python3 ping_tray_monitor_linux.py
```
The tray icon will appear in your panel/system tray.

### 4. Making a Standalone Linux Executable (Optional)
Just like on Windows, you can use `PyInstaller` on Linux to package the script into a single binary file. This means you won't have to launch it via the terminal with `python3` every time.

```bash
pip3 install pyinstaller
pyinstaller --onefile --windowed ping_tray_monitor_linux.py
```
Your standalone Linux binary will be generated inside the `dist/` folder. You can then just double-click that file in your File Manager to run the monitor.
