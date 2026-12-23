"""PyInstaller entry point of TreasureHaulBot.exe (the launcher in thbot/app.py)."""
import sys

from thbot.runtime import limit_threads

limit_threads(1)          # before numpy/cv2 load their thread pools: several clients share the computer

from thbot.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
