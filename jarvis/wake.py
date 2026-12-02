"""Wake: 'Hey Jarvis' + double-clap. Nice to have, never required.
If no wake-word lib is installed, wait_for_wake() just returns True
immediately and main.py uses push-to-talk (Enter) instead.
"""
import time

try:
    import sounddevice as sd
except ImportError:
    sd = None


def wait_for_wake(word="hey jarvis", timeout=None):
    """Block until wake, Enter, or timeout. Returns 'wake' | 'key' | 'timeout'."""
    # No mic at all? Don't block the demo.
    if sd is None:
        return "key"
    # Try double-clap: two loud peaks within 1 second.
    if _double_clap(timeout=timeout or 30):
        return "wake"
    return "timeout"


def _double_clap(timeout=30):
    """Simple energy detector. Two claps > threshold, 0.15–1.0s apart."""
    if sd is None:
        return False
    try:
        import numpy as np
    except ImportError:
        return False
    start = time.time()
    first = None
    while time.time() - start < timeout:
        chunk = sd.rec(2048, samplerate=16000, channels=1, dtype="float32")
        sd.wait()
        peak = float(np.abs(chunk).max())
        if peak > 0.6:  # loud, short — a clap, not speech
            if first is None:
                first = time.time()
            elif time.time() - first < 1.0:
                return True
            else:
                first = time.time()
            time.sleep(0.2)  # don't double-count one clap
    return False


def listen_for_wake_word():
    """Placeholder for a real wake-word engine (openwakeword / Porcupine).
    Not bundled — it needs a model file and a key. The clap + Enter
    fallback above is what the demo actually uses."""
    return False
