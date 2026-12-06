# Windows Packaging

This directory contains the configuration used to build SimFleet Studio
for Windows x64.

## Build Requirements

- Windows x64.
- Python 3.12.
- Git, to install the educational SimFleet dependency.
- NSIS 3.13, for the installer.

Use a dedicated Python environment and install the project dependencies
and build tools from the repository root:

```powershell
python -m pip install -r requirements-lock-win-py312.txt
python -m pip install -r packaging\windows\requirements-build.txt
python -m pip check
```

The build requirements pin PyInstaller and its community hooks separately
from the application dependencies. Activate the build environment before
running these commands, or invoke its `Scripts\python.exe` explicitly. The
frozen application dependencies were tested on Windows x64 with Python 3.12.

## Build the Application

From the repository root in PowerShell, run PyInstaller with the Python
interpreter from the build environment. The following example keeps generated
files outside the repository, in the current user's local application data:

```powershell
$buildRoot = Join-Path $env:LOCALAPPDATA 'SimFleetStudioBuild\pyinstaller'
python -m PyInstaller --workpath (Join-Path $buildRoot 'build') --distpath (Join-Path $buildRoot 'dist') packaging\windows\simfleet_studio.spec
```

Choose different output paths for parallel or retained builds. PyInstaller
may ask before replacing an existing distribution directory; close any running
application before rebuilding. The generated `dist\SimFleetStudio` directory
contains `SimFleetStudio.exe`, `SimFleetWorker.exe`, and their supporting
files. Keep the complete directory together; the main executable is not a
standalone file. You may set `$buildRoot` to another writable location with
enough free space.

## Verify the Build

Launch `SimFleetStudio.exe` from the generated directory and confirm that:

1. The web interface opens in a browser.
2. The SPADE server starts and stops from the Execution tab.
3. A scenario runs with visible logs and finishes successfully.
4. Results can be downloaded and opened.
5. The simulation process does not open a console window.

Run the application and its processes without requiring the build environment
to be activated. The packaged application stores its user data separately
from the installation directory, under `%LOCALAPPDATA%\SimFleet Studio\data`
unless `SIMFLEET_WEB_DATA` is set.

## NSIS Installer

The NSIS installer script and its build instructions are not yet available.
They will be added after the installer has been implemented and tested.
The existing PyInstaller build is a test distribution, not an installer.
