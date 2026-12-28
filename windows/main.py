"""Barq Download – download manager for Windows."""
import sys


def run():
    from barq import nativehost
    if nativehost.is_native_launch(sys.argv):
        sys.exit(nativehost.run(sys.argv))
    if len(sys.argv) > 1 and sys.argv[1] == "--uninstall":
        from barq import winsys
        winsys.cleanup()
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        from barq import selftest
        sys.exit(selftest.run(sys.argv[2:]))
    from barq import app
    sys.exit(app.main(sys.argv))


if __name__ == "__main__":
    run()
