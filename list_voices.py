"""List the Windows voices pyttsx3 can use. Run: python list_voices.py
Pick a name, put it in config.toml as pyttsx3_voice = "Zira"
"""
import pyttsx3

engine = pyttsx3.init()
for i, v in enumerate(engine.getProperty("voices")):
    print(f"{i}: {v.name}  —  {v.id}")
print("\nTip: in config.toml set pyttsx3_voice to part of a name, e.g. \"Zira\".")
print("For a much more natural voice, install Edge TTS instead:")
print("  pip install edge-tts   (needs internet, not local — see README)")
