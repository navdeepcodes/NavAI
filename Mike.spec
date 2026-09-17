# PyInstaller build spec for Mike.
#
# Why a spec file instead of CLI flags: `--collect-submodules tools` on the
# command line silently dropped tools.browser, tools.ide, tools.system, and
# tools.permissions from the build — confirmed by inspecting the built
# PYZ archive's own table of contents, even though
# PyInstaller.utils.hooks.collect_submodules('tools') called directly finds
# all of them correctly. Building the hidden-import list explicitly here,
# the same way a hook would, is what actually gets it right — and it's
# reproducible without remembering a long CLI invocation.
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# tools/ is walked at runtime by tools/tool_registry.py via
# pkgutil.iter_modules — every submodule has to be physically present in
# the frozen bundle for that discovery to find it, since nothing here
# imports them by name in ordinary Python source, so PyInstaller's normal
# static-import-graph analysis never finds a reason to include them.
#
# PyInstaller.utils.hooks.collect_submodules('tools') looks like the right
# tool for exactly this — and returns the correct 49-entry list when called
# directly in a REPL — but passing that list as `hiddenimports` here silently
# dropped tools.browser, tools.ide, tools.system, and tools.permissions from
# the built PYZ archive every time (confirmed by inspecting the archive's own
# table of contents after the build; no error or warning anywhere in the log
# explains it). Listed explicitly by hand instead: verbose, but it is what
# actually produces a correct build, checked the same way. Keep this in sync
# with `find tools -name "*.py" ! -name "__init__.py"` when tools/ changes —
# app.py's startup capability check (see ui/app.py) fails loudly if a tool
# package goes missing from a future build, so a drift here cannot ship
# silently again.
hidden_imports = [
    'tools.base_tool', 'tools.brain_lab', 'tools.schema',
    'tools.tool_context', 'tools.tool_metadata', 'tools.tool_permission',
    'tools.tool_registry', 'tools.tool_result',
    'tools.browser', 'tools.browser.browser_capabilities',
    'tools.browser.browser_session', 'tools.browser.browser_tool',
    'tools.browser.open_browser', 'tools.browser.open_url',
    'tools.browser.search_browser',
    'tools.compute', 'tools.compute.calculator',
    'tools.email', 'tools.email.actions', 'tools.email.email_tool',
    'tools.email.gmail_client', 'tools.email.models', 'tools.email.oauth',
    'tools.email.utils',
    'tools.filesystem', 'tools.filesystem.actions',
    'tools.filesystem.document_reader', 'tools.filesystem.edits',
    'tools.filesystem.file_manager', 'tools.filesystem.filesystem_tool',
    'tools.filesystem.models', 'tools.filesystem.path_utils',
    'tools.filesystem.spreadsheet',
    'tools.ide', 'tools.ide.ide_tool',
    'tools.permissions', 'tools.permissions.permission_manager',
    'tools.permissions.policies',
    'tools.project', 'tools.project.inspect',
    'tools.system', 'tools.system.actions', 'tools.system.system_tool',
    'tools.terminal', 'tools.terminal.actions', 'tools.terminal.terminal_tool',
    'tools.verify', 'tools.verify.checks',
]

datas = collect_data_files('soundfile') + collect_data_files('pptx')

# qwen_worker.py is never imported by Mike's own process — it's handed by
# *path* to a completely separate Python interpreter (the standalone voice
# install) as a subprocess argument. Compiling it into the PYZ archive like
# ordinary source (which the tools/ hidden-imports above do on purpose)
# would make it unopenable by that other interpreter: __file__ inside a
# frozen module doesn't point at a real path on disk. It has to ship as a
# plain, on-disk data file instead, at the same relative path it has in the
# source tree — voice/providers/qwen.py's _worker_script_path() resolves it
# there via sys._MEIPASS at runtime. Confirmed live: without this, the
# neural voice failed dead silent in the packaged app (stderr is discarded
# on purpose in _ensure_worker) and fell back to the system voice every
# single time.
datas += [('voice/providers/qwen_worker.py', 'voice/providers')]

a = Analysis(
    ['ui/app.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Mike',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='build_assets/Mike.icns',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Mike',
)

app = BUNDLE(
    coll,
    name='Mike.app',
    icon='build_assets/Mike.icns',
    bundle_identifier='com.mikeassistant.app',
    info_plist={
        'CFBundleName': 'Mike',
        'CFBundleDisplayName': 'Mike',
        'CFBundleShortVersionString': '1.0.0',
        'CFBundleVersion': '1.0.0',
        'NSMicrophoneUsageDescription':
            'Mike listens for the wake word and for what you say when you '
            'talk to him. Nothing is sent anywhere — recognition happens '
            'entirely on this Mac.',
        'NSAppleEventsUsageDescription':
            'Mike uses this to tell what app is in front of you, so he '
            'knows what you\'re working on.',
        'LSUIElement': False,
    },
)
