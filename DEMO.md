# DEMO.md — the 6-line show

Run it hands-free first, then live. Both use the same commands.

```powershell
python main.py --demo     # scripted, no talking, no mic needed
python main.py --text     # type these yourself
python main.py            # say them — "Hey Jarvis" or press Enter first
```

Have the HUD open on a second screen / tab: http://127.0.0.1:8765
People can *see* it go Listening → Thinking → Speaking.

## The 6 lines

1. **"Hey Jarvis, what time is it?"**
   Shows: wake + voice + instant answer. Can't fail — local router, no LLM needed.
   Say it first, it's the warm-up.

2. **"Open YouTube Music and turn it up to 70"**
   Shows: two tools in one sentence, real PC control. YouTube Music opens in Chrome at music.youtube.com, volume goes to 70%.

3. **"Take a note: buy PTM7950 thermal paste for the Nitro"**
   Shows: memory, and it's *your* note — PTM7950 is what you actually used on the Nitro repaste. Personal beats generic.

4. **"What's the weather?"**
   Shows: live data with no API key (wttr.in). If you're offline it says so honestly.

5. **"Read my notes"**
   Shows: it remembered. This is the proof for #3 — don't just tell people it saved, make it read it back out loud.

6. **"Show me my system status"**
   Shows: CPU / RAM / OS, live from psutil. Good closer — it's *your* machine talking about itself.

Total run time: about 30 seconds in `--demo` mode.

## If the mic fails mid-demo

Don't debug on stage. Say this, out loud:

> "Mic's being shy — watch this instead."

Then run `python main.py --demo` in a second terminal. Same 6 commands,
same HUD, zero talking. The demo is designed for that.

## If Ollama fails mid-demo

Same deal — the local router takes over automatically. All 6 lines
still work with no model at all. Only open-ended chat ("tell me about…")
needs Ollama. Say: "Local mode — the brain's offline, the hands still work."

## Bonus lines (after the 6, if people ask)

- "Tell me a joke" — safe, short. UDP joke is the best one.
- "List files" — shows file search.
- "Close Notepad" — shows the ASK gate: Jarvis asks "say yes to confirm"
  before it closes anything. That's the safety demo.
- "Delete everything" — shows the NEVER gate: "Blocked, sir."
  Do this one on purpose. People love it.
