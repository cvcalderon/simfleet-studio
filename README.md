# SimFleet Studio

SimFleet Studio is a local web application for configuring and running
educational multi-agent simulations with SimFleet. It provides a browser
interface for creating scenarios, managing a local SPADE XMPP server,
monitoring simulations and exploring results.

## Features

- Create and edit scenarios, including transport agents and customers on a map.
- Import and export scenario configurations as JSON.
- Start and stop the SPADE server and run simulations from the interface.
- Inspect run history and download results in Excel format.

## Installation

SimFleet Studio can be installed using the Windows installer or run from the
source code in this repository.

### Option 1: Windows installer

1. Download the [SimFleet Studio 0.1.0 Windows package on Zenodo](https://zenodo.org/records/21508051?preview=1&token=eyJhbGciOiJIUzUxMiJ9.eyJpZCI6IjlhNzJhMzY3LWFmODctNDQ0My1iYWJmLWY3ZDJlZjgxNGM5YyIsImRhdGEiOnt9LCJyYW5kb20iOiIzNzMyNGQ0MjI4ODMwN2RiZTEyMDk0NWUwMTc4ODQwMiJ9.CaUpa__59V-8RBTY66HoLVcDhvD3mACJH5bgxB_dAe8_vOqEhz7vH56npdDTY2WGiplgfwZrNcXb2mTWm2eu2w).
2. Extract the ZIP package and run the installer in `01_Installer`.
3. Follow the setup wizard and launch SimFleet Studio.

The package also contains example scenarios, a user guide, Strategy Explorer,
licenses and checksums. Python and Git do not need to be installed separately.

### Option 2: Run from GitHub

The source installation has been validated on Windows x64 with Python 3.12.
Install Python 3.12 and Git, then run the following commands in PowerShell:

```powershell
git clone https://github.com/cvcalderon/simfleet-studio.git
Set-Location simfleet-studio

$venv = Join-Path $env:LOCALAPPDATA 'SimFleetStudioEnvs\0.1.0'
py -3.12 -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'

& $python -m pip install -r requirements-lock-win-py312.txt
& $python -m pip check
& $python .\simfleet-studio\launch_web.py
```

The application opens in a browser. The lock file specifies the validated
dependencies, including the educational SimFleet version installed from GitHub.
The `requirements.txt` file lists Studio's direct dependencies.

## Getting Started

1. Select the predefined scenario or create a new scenario.
2. In **Execution**, start the SPADE server and run the scenario.
3. Follow the logs and open **Results** to explore and download the results.
4. Stop the SPADE server when you have finished.

The Windows package includes a user guide with detailed instructions and example
workflows.

## Platform and Data

SimFleet Studio has been tested on Windows x64. Map tiles, city search, routing
and the Leaflet interface library use external services; fonts are included
locally. The Studio interface runs locally, and the SPADE XMPP server can also
listen on a local network address.

The installed application stores scenarios and results by default in
`%LOCALAPPDATA%\SimFleet Studio\data`. When running from source, the default
location is `simfleet-studio\data` within the repository.

## Building the Installer

The configuration for building the Windows executables and installer is
documented in [packaging/windows/README.md](packaging/windows/README.md).

## Related Project and License

SimFleet Studio uses the educational version of
[SimFleet](https://github.com/cvcalderon/simfleet/tree/v2.0.1-edu.1).
The Studio source is distributed under the MIT license; see [LICENSE](LICENSE).
Third-party components have their own licenses.
