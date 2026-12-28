"""Before PyInstaller: the icon of the program, the Firefox copy of the extension, the version number."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "1.0.0"
    with open(os.path.join(ROOT, "barq", "_version.py"), "w") as f:
        f.write(f'VERSION = "{version}"\n')
    from PySide6.QtWidgets import QApplication
    app = QApplication(["x"])
    from barq.ui import icons
    from PIL import Image
    tmp = os.path.join(ROOT, "build", "icon")
    os.makedirs(tmp, exist_ok=True)
    imgs = []
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        p = os.path.join(tmp, f"{s}.png")
        icons.draw("app", s).save(p)
        imgs.append(Image.open(p).convert("RGBA"))
    imgs[-1].save(os.path.join(ROOT, "installer", "app.ico"), sizes=[(i.width, i.height) for i in imgs], append_images=imgs[:-1])
    ext = os.path.join(ROOT, "extension")
    ff = os.path.join(ROOT, "extension-firefox")
    shutil.rmtree(ff, ignore_errors=True)
    shutil.copytree(ext, ff)
    os.replace(os.path.join(ff, "manifest-firefox.json"), os.path.join(ff, "manifest.json"))
    stage = os.path.join(ROOT, "build", "extension")
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(ext, stage, ignore=shutil.ignore_patterns("manifest-firefox.json"))
    import json
    for d in (stage, ff):
        mpath = os.path.join(d, "manifest.json")
        m = json.load(open(mpath, encoding="utf-8"))
        m["version"] = version
        json.dump(m, open(mpath, "w", encoding="utf-8"), indent=2)
    parts = [int(x) for x in version.split(".")] + [0] * 4
    vi = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({parts[0]}, {parts[1]}, {parts[2]}, 0), prodvers=({parts[0]}, {parts[1]}, {parts[2]}, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', 'Barq Download'), StringStruct('ProductName', 'Barq Download'),
      StringStruct('FileVersion', '{version}'), StringStruct('ProductVersion', '{version}'),
      StringStruct('InternalName', 'BarqDownload'), StringStruct('OriginalFilename', 'BarqDownload.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""
    with open(os.path.join(ROOT, "build", "version_info.txt"), "w") as f:
        f.write(vi)
    print("prepared", version)


if __name__ == "__main__":
    main()
