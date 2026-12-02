# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Jarvis v2 desktop app — Windows only.
# Build on Connor's Nitro (do NOT build in the Linux VM):
#   pip install pyinstaller
#   pyinstaller Jarvis.spec
# Output: dist/Jarvis.exe — double-click it, no PowerShell needed.
# The .exe still needs Ollama running (ollama serve / the Ollama app)
# and config.toml next to it if you want to change model/voice.
# First run will be slow while Ollama loads qwen3:4b into VRAM.
block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('config.toml', '.'),
        ('demo.py', '.'),
        ('jarvis', 'jarvis'),
    ],
    hiddenimports=['customtkinter', 'jarvis.brain', 'jarvis.tools',
                   'jarvis.voice', 'jarvis.state', 'jarvis.hud_server'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='Jarvis',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # windowed app — no console window behind it
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
