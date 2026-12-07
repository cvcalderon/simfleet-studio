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

The NSIS script produces the Windows x64 0.1.0 installer. It uses the
previously built PyInstaller directory and requires NSIS 3.13. From the
repository root in PowerShell, with `$buildRoot` set as above:

```powershell
$nsis = Join-Path ${env:ProgramFiles(x86)} 'NSIS\makensis.exe'
$dist = Join-Path $buildRoot 'dist\SimFleetStudio'
$outputDir = Join-Path $buildRoot 'installer'
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null
$setup = Join-Path $outputDir 'SimFleetStudio-0_1_0-Windows-x64-Setup.exe'
& $nsis "/DSTUDIO_DIST=$dist" "/DSETUP_OUTPUT=$setup" 'packaging\windows\installer.nsi'
```

Adjust `$nsis` if NSIS is installed elsewhere, and `$dist` if a different
PyInstaller output directory was used. Do not overwrite an installer that is
in use; choose a different `$outputDir` for retained builds.

The installer installs for the current user without administrator rights and
defaults to `Documents\SimFleet Studio 0.1.0`. It creates Start menu shortcuts
and offers an optional desktop shortcut. It does not support in-place upgrades
or multiple installations of version 0.1.0; uninstall the existing 0.1.0 copy
before reinstalling it. Other versions can use the same local application data
directory; back up existing scenarios and results before testing a new version.

Close Studio before uninstalling. The uninstaller removes **all** contents of
the installation's `app` directory, including files added there manually. Do
not store personal files there. Scenarios and results in local application
data are not removed. Test installation and uninstallation in a dedicated
directory before distributing any installer.

Windows application-control policies can block an unsigned executable. A
successful local build does not guarantee that it will run on other devices.
Consult the device administrator and applicable distribution requirements.
