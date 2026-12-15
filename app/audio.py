"""Turns a browser recording into samples for the speech recogniser.

Chrome records webm/opus and Safari records mp4/aac. The recording is decoded in memory with
PyAV (bundled with its own ffmpeg), so nothing is written to disk and no ffmpeg install is needed.
"""
import io


def _frames(result):
    """PyAV returns one frame or a list of them, depending on its version."""
    if result is None:
        return []
    return list(result) if isinstance(result, (list, tuple)) else [result]


def decode(recording):
    """The recording as 16 kHz mono float samples, or an empty array if it holds no audio."""
    import av
    import numpy

    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    pieces = []
    with av.open(io.BytesIO(recording), mode="r") as container:
        if not container.streams.audio:
            return numpy.zeros(0, dtype="float32")
        for frame in container.decode(container.streams.audio[0]):
            pieces += [out.to_ndarray().reshape(-1) for out in _frames(resampler.resample(frame))]
        pieces += [out.to_ndarray().reshape(-1) for out in _frames(resampler.resample(None))]
    if not pieces:
        return numpy.zeros(0, dtype="float32")
    return numpy.concatenate(pieces).astype("float32") / 32768.0


def pcm(recording):
    """Raw 16-bit little-endian samples at 16 kHz, as the page sends them, as float samples."""
    import numpy

    return numpy.frombuffer(recording[: len(recording) // 2 * 2], dtype="<i2").astype("float32") / 32768.0
