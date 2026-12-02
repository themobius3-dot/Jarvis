"""Demo: scripted 6-command run. No mic needed. Proves the loop works
in front of people even if the room is noisy or Ollama is down.
"""
DEMO_COMMANDS = [
    "What time is it?",
    "Open YouTube Music and turn it up to 70",
    "Take a note: buy PTM7950 thermal paste for the Nitro",
    "What's the weather?",
    "Read my notes",
    "Show me my system status",
]


def run_demo(brain, tools, voice, hud_state):
    """Run the 6 commands in order. Returns list of (heard, reply)."""
    results = []
    for cmd in DEMO_COMMANDS:
        hud_state.set_status("Listening", heard=cmd)
        hud_state.add_log("heard", cmd)
        hud_state.set_status("Thinking", heard=cmd)
        reply, _ = brain.respond(cmd, tools)
        hud_state.add_log("reply", reply)
        hud_state.set_status("Speaking", heard=cmd, response=reply)
        voice.speak(reply)
        results.append((cmd, reply))
    hud_state.set_status("Idle")
    return results
