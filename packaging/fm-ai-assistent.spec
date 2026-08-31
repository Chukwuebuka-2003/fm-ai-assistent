from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
datas = [(str(root / "src/fm_ai/web/templates"), "fm_ai/web/templates")]
datas += [(str(root / "src/fm_ai/mcp/java_contract.json"), "fm_ai/mcp")]
datas += collect_data_files("mcp")
hiddenimports = collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"))
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("pydantic_settings")
hiddenimports += collect_submodules("aiosqlite")
hiddenimports += ["sqlalchemy.dialects.sqlite.aiosqlite"]

analysis = Analysis(
    [str(root / "src/fm_ai/__main__.py")],
    pathex=[str(root / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["mcp.cli", "typer"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
executable = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="fm-ai-assistent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
)
