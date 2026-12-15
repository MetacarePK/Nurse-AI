"""How fast Mia speaks and listens on this server.

    docker compose exec app python -m app.bench
"""
import os
import tempfile
import time

from app import speech


def main():
    mia = speech.Mia(tempfile.mkdtemp())
    print(f"CPU cores: {os.cpu_count()}   threads used per model: {mia._threads()}")

    started = time.monotonic()
    mia._voice_model()
    mia._hearing_model()
    print(f"Loading both models: {time.monotonic() - started:.1f}s (once, when the app starts)")

    question = "Over the last 2 weeks, how often have you been bothered by feeling down, depressed, or hopeless?"
    for attempt in (1, 2):
        started = time.monotonic()
        samples, rate = mia._voice_model().create(question, voice=speech.voice_name(), speed=1.0, lang="en-us")
        took = time.monotonic() - started
    seconds = len(samples) / rate
    print(f"Making Mia's voice for one question: {took:.1f}s for {seconds:.1f}s of speech "
          f"({took / seconds:.2f}x real time; below 1.0 keeps up)")

    started = time.monotonic()
    audio = speech._compress(samples, rate)
    print(f"Compressing it: {time.monotonic() - started:.2f}s, {len(audio) / 1024:.0f} KB")

    reply, rate = mia._voice_model().create("No, not at all.", voice=speech.voice_name(), speed=1.0, lang="en-us")
    recording = speech._compress(reply, rate)
    for attempt in (1, 2):
        started = time.monotonic()
        words = mia.transcribe(recording)
        took = time.monotonic() - started
    print(f"Understanding a short reply: {took:.1f}s, heard \"{words}\"")


if __name__ == "__main__":
    main()
