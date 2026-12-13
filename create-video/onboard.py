import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider import setup_remote, stop
cfg = setup_remote()
import modal
from imageio_ffmpeg import get_ffmpeg_exe
import subprocess
subprocess.run([get_ffmpeg_exe(), "-version"], stdout=subprocess.DEVNULL, check=True)
if not (Path(cfg["home"])/".modal.toml").is_file():
    stop("Modal account missing. Sign in to Modal on this host.")
print("Agent executable, local decoder, Modal profile and voice configuration found. Remote voice bytes checked at synthesis.")
