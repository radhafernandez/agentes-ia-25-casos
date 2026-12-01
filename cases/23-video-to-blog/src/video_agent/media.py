"""Video: duración, audio para transcribir y fotogramas, con ffmpeg (binario incluido en imageio-ffmpeg, sin apt).

El video se copia por partes a un directorio temporal (BlobStore.download_to) y se borra al terminar.
Audio: FLAC mono a 16 kHz, formato aceptado por Transcribe, Chirp y Azure AI Speech (unos 70 MB por hora).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


def ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(args: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", *args], capture_output=True, text=True, timeout=timeout, check=False)


def duration_s(path: Path) -> float:
    r = _run(["-i", str(path)], timeout=120)  # sin salida: ffmpeg informa la duración en stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if not m:
        raise ValueError("no se pudo leer la duración: el archivo no es un video válido")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def has_audio(path: Path) -> bool:
    return "Audio:" in _run(["-i", str(path)], timeout=120).stderr


def extract_audio(video: Path, out: Path) -> Path:
    r = _run(["-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", str(out)])
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg no pudo extraer el audio: {r.stderr[-300:]}")
    return out


def frame(video: Path, at_s: float, out: Path, width: int = 1280) -> Path:
    r = _run(["-y", "-ss", f"{max(at_s, 0):.2f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(out)], timeout=120)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg no pudo extraer el fotograma en {at_s:.1f} s")
    return out


def synthetic_video(out: Path, seconds: float) -> Path:
    """Video de prueba: barras de color con contador y un tono, 1 fotograma por segundo y baja resolución."""
    r = _run(["-y", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=1:duration={seconds:.1f}", "-f", "lavfi",
              "-i", f"sine=frequency=440:sample_rate=16000:duration={seconds:.1f}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "40",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "24k", "-shortest", str(out)], timeout=600)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-300:])
    return out


def ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"
