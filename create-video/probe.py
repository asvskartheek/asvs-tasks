from imageio_ffmpeg import get_ffmpeg_exe
import subprocess

binary = get_ffmpeg_exe()
subprocess.run([binary, "-v", "error", "-f", "lavfi", "-i", "color=s=16x16",
                "-frames:v", "1", "-an", "-threads", "1", "-c:v", "libx264", "probe.mp4"], check=True)
print("H.264 encoder available")
