from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files


repo_dir = Path(SPECPATH).parents[1]
app_dir = repo_dir / "simfleet-studio"

packages = [
    "aiosqlite",
    "certifi",
    "fastapi",
    "openpyxl",
    "pydantic",
    "uvicorn",
    "websockets",
    "pyjabber",
    "simfleet",
    "slixmpp",
    "spade",
    "fastapi",
    "jinja2_time",
    "openpyxl",
]

datas = [(str(app_dir / "web"), "web")]
datas += collect_data_files("alembic_local", include_py_files=True)
binaries = []
hiddenimports = [
    "uvicorn.lifespan.on",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
]

for package in packages:
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_imports


def build_executable(script, name, console):
    analysis = Analysis(
        [str(script)],
        pathex=[str(app_dir)],
        binaries=binaries,
        datas=datas,
        hiddenimports=hiddenimports,
    )
    archive = PYZ(analysis.pure)
    executable = EXE(
        archive,
        analysis.scripts,
        [],
        exclude_binaries=True,
        name=name,
        console=console,
        upx=False,
    )
    return analysis, executable


studio_analysis, studio_exe = build_executable(
    app_dir / "launch_web.py", "SimFleetStudio", False
)
worker_analysis, worker_exe = build_executable(
    Path(SPECPATH) / "worker.py", "SimFleetWorker", True
)

distribution = COLLECT(
    studio_exe,
    worker_exe,
    studio_analysis.binaries,
    studio_analysis.datas,
    worker_analysis.binaries,
    worker_analysis.datas,
    name="SimFleetStudio",
    upx=False,
)
