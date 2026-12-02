"""Voice: STT (faster-whisper) + TTS (Piper, then pyttsx3, then print).
Every import is guarded. If the mic or a voice lib is missing, Jarvis
says so once and falls back to text — it never crashes on import.
"""
import os
import platform
import subprocess
import sys
import tempfile
import wave

_whisper = None
try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None

try:
    import sounddevice as sd
except ImportError:
    sd = None


class Voice:
    def __init__(self, piper_voice="", model_size="base.en", speak_rate=1.0,
                 pyttsx3_voice="", edge_voice=""):
        self.piper_voice = piper_voice
        self.model_size = model_size
        self.speak_rate = speak_rate
        self.pyttsx3_voice = pyttsx3_voice or ""
        # Edge TTS — Microsoft neural voices, e.g. "en-GB-RyanNeural"
        # (British male, very Jarvis). Needs internet, pip install edge-tts.
        # Empty = off, use Piper / pyttsx3 instead.
        self.edge_voice = edge_voice or ""
        # Flatter = more monotone. "-10%" rate, "-5Hz" pitch flattens delivery.
        self.edge_rate = "-10%"
        self.edge_pitch = "-5Hz"
        self._whisper = None
        self._piper = None
        self.available = self._check_mic()

    # -- capability checks ----------------------------------------------------
    def _check_mic(self):
        if sd is None:
            return False
        try:
            sd.query_devices(kind="input")
            return True
        except Exception:
            return False

    @property
    def stt_ok(self):
        return WhisperModel is not None and self.available

    @property
    def tts_ok(self):
        return bool(self.piper_voice and os.path.exists(self.piper_voice))

    # -- speak -----------------------------------------------------------------
    def speak(self, text):
        """Speak if we can, print always. Returns True if audio played."""
        print(f"Jarvis: {text}")
        # Edge TTS first if configured — by far the most natural voice.
        if self.edge_voice:
            try:
                return self._speak_edge(text)
            except Exception as e:
                print(f"[voice] Edge TTS failed ({e}), falling back.")
        if self.tts_ok:
            try:
                return self._speak_piper(text)
            except Exception as e:
                print(f"[voice] Piper failed ({e}), falling back.")
        # pyttsx3 fallback — no voice file needed
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", int(165 * self.speak_rate))
            # Pick a Windows voice by name, e.g. "Zira", "David", "Mark".
            # Empty = Windows default (usually David, the robotic one).
            if self.pyttsx3_voice:
                want = self.pyttsx3_voice.lower()
                for v in engine.getProperty("voices"):
                    if want in v.name.lower() or want in v.id.lower():
                        engine.setProperty("voice", v.id)
                        break
            engine.say(text)
            engine.runAndWait()
            return True
        except Exception:
            return False  # print-only mode; demo still works

    def _speak_edge(self, text):
        # edge-tts: free Microsoft neural voices, needs internet.
        # pip install edge-tts   —  voice e.g. en-GB-RyanNeural
        import asyncio
        import edge_tts
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            out = f.name
        try:
            async def _save():
                comm = edge_tts.Communicate(text, self.edge_voice,
                                            rate=self.edge_rate,
                                            pitch=self.edge_pitch)
                await comm.save(out)
            asyncio.run(_save())
            # Play mp3 on Windows via winsound? No — mp3 needs another player.
            # edge-tts saves mp3, so convert via simple playback with PowerShell
            # / default player fallback: use winsound only for wav, so use
            # subprocess with PowerShell SoundPlayer via mp3 -> use ffplay if
            # present, else open with default app in background.
            if platform.system() == "Windows":
                # Play mp3 via MCI (winmm) — built-in, synchronous, no
                # PowerShell / MediaPlayer STA issues. Returns an error
                # code if it fails, so we can fall back to pyttsx3.
                import ctypes
                winmm = ctypes.windll.winmm
                # mciSendStringW needs a quoted path (spaces in Temp path)
                def _mci(cmd):
                    buf = ctypes.create_unicode_buffer(256)
                    err = winmm.mciSendStringW(cmd, buf, 256, 0)
                    return err, buf.value
                err, _ = _mci(f'open "{out}" alias jarvisvoice')
                if err != 0:
                    raise RuntimeError(f"MCI open failed, error {err}")
                try:
                    err, _ = _mci("play jarvisvoice wait")
                    if err != 0:
                        raise RuntimeError(f"MCI play failed, error {err}")
                finally:
                    _mci("close jarvisvoice")
            else:
                self._play_wav(out)
            return True
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    def _speak_piper(self, text):
        # piper-tts CLI: piper --model voice.onnx --output_file out.wav
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            out = f.name
        try:
            subprocess.run(
                [sys.executable, "-m", "piper", "--model", self.piper_voice,
                 "--output_file", out],
                input=text.encode(), capture_output=True, timeout=30, check=True)
            self._play_wav(out)
            return True
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    @staticmethod
    def _play_wav(path):
        if platform.system() == "Windows":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME)
        elif sd is not None:
            import soundfile as sf  # optional; only if installed
            data, rate = sf.read(path)
            sd.play(data, rate)
            sd.wait()
        else:
            # aplay / afplay as last resort
            player = "afplay" if platform.system() == "Darwin" else "aplay"
            subprocess.run([player, path], capture_output=True)

    # -- listen ----------------------------------------------------------------
    def listen(self, seconds=8):
        """Record `seconds` of mic, transcribe locally. Raises VoiceError if no mic."""
        if not self.stt_ok:
            raise VoiceError(
                "No mic / faster-whisper here, sir. Use --text mode, or install: "
                "pip install faster-whisper sounddevice, and check mic permission.")
        if self._whisper is None:
            # tiny/base is fast; base.en is the sweet spot for a demo
            self._whisper = WhisperModel(self.model_size, device="auto",
                                         compute_type="int8")
        import numpy as np
        rec = sd.rec(int(seconds * 16000), samplerate=16000, channels=1, dtype="float32")
        sd.wait()
        audio = rec.flatten()
        # quick silence check — don't send dead air to Whisper
        if float(np.abs(audio).max()) < 0.01:
            return ""
        segments, _ = self._whisper.transcribe(audio, language="en", beam_size=1)
        return " ".join(s.text for s in segments).strip()

    def mic_level(self):
        """0.0–1.0 peak level for the HUD. 0 if no mic."""
        if sd is None:
            return 0.0
        try:
            import numpy as np
            chunk = sd.rec(1024, samplerate=16000, channels=1, dtype="float32")
            sd.wait()
            return float(min(1.0, np.abs(chunk).max() * 4))
        except Exception:
            return 0.0


class VoiceError(Exception):
    pass
