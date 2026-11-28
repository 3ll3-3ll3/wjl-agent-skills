# 本地构建：统一 VC 运行库；Qt 使用 Windows 自带 ICU，不能混入 PATH 中的 Poppler ICU。
from pathlib import Path
import importlib.util

project_root = Path(SPECPATH)
qt_root = Path(importlib.util.find_spec('PySide6').origin).parent
a = Analysis(
    [str(project_root / 'tgctl_launcher.py')],
    pathex=[str(project_root / 'src')],
    binaries=[], datas=[], hiddenimports=['encodings.idna'],
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[],
    noarchive=False, optimize=0,
)
runtime_names = {'vcruntime140.dll', 'vcruntime140_1.dll'}
# PyInstaller 可能从构建机 PATH 收集同名的第三方 ICU。Qt Windows 版
# 需要系统 ICU 的无版本后缀导出；Poppler ICU 的导出带版本后缀，会导致
# QtWidgets 报“找不到指定的程序”。这些系统 DLL 必须留给 Windows 加载。
a.binaries = [entry for entry in a.binaries
              if not Path(entry[0]).name.casefold().startswith(('icuuc', 'icuin', 'icudt'))]
for index, (destination, source, kind) in enumerate(a.binaries):
    name = Path(destination).name
    if name.casefold() in runtime_names:
        matching = qt_root / name
        if not matching.is_file():
            raise RuntimeError('缺少 PySide6 对应的 VC 运行库，停止构建')
        a.binaries[index] = (destination, str(matching), kind)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [], name='tgctl',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    upx_exclude=[], runtime_tmpdir=None, console=True,
    disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
