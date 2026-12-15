import io

import numpy
import pytest

av = pytest.importorskip("av")

from app import audio  # noqa: E402


def recording(container, codec):
    """A short tone, recorded the way a browser would."""
    buffer = io.BytesIO()
    out = av.open(buffer, "w", format=container)
    stream = out.add_stream(codec, rate=48000)
    stream.layout = "mono"
    for n in range(20):
        t = (numpy.arange(1024) + n * 1024) / 48000
        samples = (0.3 * numpy.sin(2 * numpy.pi * 440 * t)).astype("float32")[None, :]
        frame = av.AudioFrame.from_ndarray(samples, format="fltp", layout="mono")
        frame.sample_rate = 48000
        for packet in stream.encode(frame):
            out.mux(packet)
    for packet in stream.encode(None):
        out.mux(packet)
    out.close()
    return buffer.getvalue()


@pytest.mark.parametrize("container, codec", [("webm", "libopus"), ("mp4", "aac")])
def test_browser_recordings_are_decoded(container, codec):
    samples = audio.decode(recording(container, codec))
    assert samples.dtype == numpy.float32
    assert 0.3 < len(samples) / 16000 < 0.6          # 20 x 1024 samples at 48 kHz
    assert 0.1 < float(numpy.abs(samples).max()) <= 1.0


def test_garbage_is_an_error_not_a_hang():
    with pytest.raises(Exception):
        audio.decode(b"not audio at all")
