# PyInstaller spec for the macOS app.  Build with:  ./scripts/build_mac.sh
import sys
from PyInstaller.utils.hooks import collect_all

datas = [("ui", "ui"), ("data/reference", "data/reference"), ("data/inputs", "data/inputs"),
         ("data/cache", "data/cache"), ("assets/icon.png", "assets"), ("assets/icon.ico", "assets"),
         ("build/defaults.json", ".")]
binaries, hiddenimports = [], []
d, b, h = collect_all("webview")
datas += d; binaries += b; hiddenimports += h

a = Analysis(["woodmiles_desktop.py"], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports + ["woodmiles.uba_import"],
             excludes=["streamlit", "pydeck", "matplotlib", "tkinter", "IPython", "pytest", "PIL"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="WoodMiles", console=False, icon="assets/icon.icns")
coll = COLLECT(exe, a.binaries, a.datas, name="WoodMiles")
app = BUNDLE(coll, name="WoodMiles.app", icon="assets/icon.icns", bundle_identifier="com.swiftprosys.woodmiles",
             info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "1.0.0",
                         "LSMinimumSystemVersion": "11.0", "CFBundleDisplayName": "WoodMiles"})
