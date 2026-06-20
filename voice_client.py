"""Voice input/output helpers for the desk pet."""

from __future__ import annotations

import asyncio
import os
import queue
import re
import tempfile
import threading
import time

import speech_recognition as sr

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
FAST_MODEL = "tiny"          # for interim (streaming) transcription
ACCURATE_MODEL = os.getenv("WHISPER_MODEL", "small")  # for final result

_models: dict[str, object] = {}
_models_lock = threading.Lock()


def preload_model() -> None:
    """Start loading both whisper models in background."""
    def _load():
        _get_model(FAST_MODEL)
        _get_model(ACCURATE_MODEL)
    t = threading.Thread(target=_load, daemon=True)
    t.start()


def _get_model(size: str):
    """Lazy-load a faster-whisper model (singleton per size, thread-safe)."""
    if size in _models:
        return _models[size]
    with _models_lock:
        if size in _models:
            return _models[size]
        from faster_whisper import WhisperModel
        model = WhisperModel(size, device="cpu", compute_type="int8")
        _models[size] = model
        return model


def _get_voice() -> str:
    return os.getenv("DESK_PET_VOICE") or DEFAULT_VOICE


def strip_for_tts(text: str) -> str:
    """Remove newlines and collapse whitespace so TTS flows naturally."""
    return re.sub(r"\s+", " ", text).strip()


def _transcribe_bytes(audio_bytes: bytes, sample_rate: int, sample_width: int, model_size: str) -> str | None:
    """Transcribe raw PCM audio with the given whisper model size."""
    audio = sr.AudioData(audio_bytes, sample_rate, sample_width)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(audio.get_wav_data())
        tmp_path = tmp.name
    try:
        model = _get_model(model_size)
        segments, _info = model.transcribe(tmp_path, language="zh", beam_size=5)
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
        return text or None
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def listen_streaming(
    stop_event: threading.Event,
    on_partial,
    timeout: int = 30,
    interval: float = 0.9,
) -> str | None:
    """Record and show interim transcriptions as you speak.

    *on_partial* is called from a background thread with each interim result.
    The caller should use ``root.after(0, ...)`` to update the GUI safely.

    Returns the final (accurate) transcription, or None.
    """
    recognizer = sr.Recognizer()
    buffer_lock = threading.Lock()
    frames: list[bytes] = []
    transcribe_signal = threading.Event()
    final_text: list[str | None] = [None]

    def _worker(sample_rate: int, sample_width: int) -> None:
        """Background thread: interim†fast, then final†accurate."""
        while not stop_event.is_set():
            if not transcribe_signal.wait(timeout=0.5):
                continue
            transcribe_signal.clear()

            with buffer_lock:
                if not frames:
                    continue
                chunk_copy = b"".join(frames)

            text = _transcribe_bytes(chunk_copy, sample_rate, sample_width, FAST_MODEL)
            if text:
                try:
                    on_partial(text)
                except Exception:
                    pass

        # Final pass with the accurate model
        with buffer_lock:
            if frames:
                full_audio = b"".join(frames)
            else:
                return
        final_text[0] = _transcribe_bytes(full_audio, sample_rate, sample_width, ACCURATE_MODEL)

    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.6)
            worker = threading.Thread(
                target=_worker,
                args=(source.SAMPLE_RATE, source.SAMPLE_WIDTH),
                daemon=True,
            )
            worker.start()

            t0 = time.monotonic()
            last_signal = 0.0
            while not stop_event.is_set():
                if time.monotonic() - t0 > timeout:
                    break
                try:
                    chunk = source.stream.read(source.CHUNK)
                except (OSError, IOError):
                    break

                with buffer_lock:
                    frames.append(chunk)

                now = time.monotonic()
                if now - last_signal >= interval and frames:
                    transcribe_signal.set()
                    last_signal = now
    finally:
        stop_event.set()  # tell worker to stop
        worker.join(timeout=15)

    if not frames:
        return None
    # If worker didn't produce a final result, do it here
    if final_text[0] is None:
        final_text[0] = _transcribe_bytes(b"".join(frames), source.SAMPLE_RATE, source.SAMPLE_WIDTH, ACCURATE_MODEL)
    return final_text[0]


# ---------------------------------------------------------------------------
# TTS pipeline — generate next sentence while current one is playing
# ---------------------------------------------------------------------------

class TTSQueue:
    """Pipeline: enqueue text → MP3 generated in background → played sequentially."""

    def __init__(self) -> None:
        self._text_in: queue.Queue[str | None] = queue.Queue()
        self._files_out: queue.Queue[str | None] = queue.Queue()
        self._generator = threading.Thread(target=self._generate_loop, daemon=True)
        self._player = threading.Thread(target=self._play_loop, daemon=True)
        self._generator.start()
        self._player.start()

    def enqueue(self, text: str) -> None:
        text = strip_for_tts(text)
        if text:
            self._text_in.put(text)

    def finish(self) -> None:
        self._text_in.put(None)

    def _generate_loop(self) -> None:
        while True:
            text = self._text_in.get()
            if text is None:
                self._files_out.put(None)
                break
            path = self._generate_mp3(text)
            if path:
                self._files_out.put(path)

    def _generate_mp3(self, text: str) -> str | None:
        try:
            return asyncio.run(_generate_async(text))
        except Exception:
            return None

    def _play_loop(self) -> None:
        while True:
            path = self._files_out.get()
            if path is None:
                break
            _play_mp3(path)
            _cleanup_tmp(path)


def speak(text: str) -> None:
    """One-shot TTS (non-blocking, may overlap)."""
    t = threading.Thread(target=_run_speak, args=(text,), daemon=True)
    t.start()


def _run_speak(text: str) -> None:
    try:
        path = asyncio.run(_generate_async(text))
        if path:
            _play_mp3(path)
            _cleanup_tmp(path)
    except Exception:
        pass


async def _generate_async(text: str) -> str | None:
    import edge_tts
    communicate = edge_tts.Communicate(strip_for_tts(text), _get_voice())
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        await communicate.save(tmp_path)
    except Exception:
        _cleanup_tmp(tmp_path)
        return None
    return tmp_path


def _play_mp3(path: str) -> None:
    """Play MP3 using Windows MCI (built-in, no extra deps)."""
    import ctypes.wintypes
    winmm = ctypes.windll.winmm
    alias = f"deskpet_{id(path)}"
    winmm.mciSendStringW(f'open "{path}" alias {alias}'.encode("utf-16-le"), None, 0, None)
    winmm.mciSendStringW(f"play {alias} wait".encode("utf-16-le"), None, 0, None)
    winmm.mciSendStringW(f"close {alias}".encode("utf-16-le"), None, 0, None)


def _cleanup_tmp(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass
