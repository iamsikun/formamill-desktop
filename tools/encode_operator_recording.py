"""Encode the actual captured operator-test window frames as a local MP4."""
import argparse
import json
from pathlib import Path
import subprocess

from imageio_ffmpeg import get_ffmpeg_exe


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture", type=Path)
    args = p.parse_args()
    result = json.loads((args.capture / "operator-workflow.json").read_text())
    fps = result["nominal_fps"]
    assert result["status"] == "PASS" and result["recorded_frames"] >= 30 and fps
    frames = args.capture / "frames"
    assert len(list(frames.glob("*.png"))) == result["recorded_frames"]
    output = args.capture / "operator-workflow.mp4"
    subprocess.run([get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
                    "-i", str(frames / "%06d.png"), "-c:v", "libx264", "-crf", "22", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(output)], check=True)
    print(output)


if __name__ == "__main__":
    main()
