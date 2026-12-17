# SimFleet Studio

SimFleet Studio is a software tool designed to support learning, research and the evaluation of operational policies and strategies in academic and professional contexts related to mobility, transport and logistics.

Built on the SimFleet framework and the SPADE multi-agent platform, it provides an integrated web-based environment for configuring, executing, visualising and analysing multi-agent simulations. Its graphical interface simplifies the design and management of simulation experiments without requiring programming knowledge for routine operation.

SimFleet Studio facilitates reproducible experimentation, simulation-based learning and the comparative analysis of fleet allocation strategies.

## Features

- Graphical configuration of georeferenced simulation scenarios.
- Generation, parameterisation and management of transport and customer agents.
- Import and export of scenario configurations in JSON format.
- Experimentation with alternative fleet allocation strategies: Minimum Estimated - Time, Minimum Workload and Epsilon Constraint.
- Integrated management of the simulation engine and SPADE XMPP communication server.
- Simulation execution, monitoring and visualisation.
- Scenario management and experiment history.
- Statistical analysis and interactive visualisation of performance indicators.
- Export of results in Excel and structured research data formats.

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
