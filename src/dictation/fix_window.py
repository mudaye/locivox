"""
A small window for correcting the last dictation. Runs as its own process:
reads the text as JSON on stdin and writes the corrected version to stdout.
"""

from __future__ import annotations

import json
import sys

from src.dictation.text import corrections


def main() -> None:
    import tkinter as tk

    request = json.loads(sys.stdin.read())
    window = tk.Tk()
    window.title("Fix the last dictation")
    window.attributes("-topmost", True)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)

    help_text = "Correct the text. Then tick the words Locivox should always fix."
    if request["can_save"]:
        help_text += " The recording is saved on this computer to test new models."
    tk.Label(window, text=help_text, wraplength=460, justify="left").grid(
        sticky="w", padx=12, pady=(12, 4)
    )
    box = tk.Text(window, width=60, height=6, wrap="word", font=("", 12), undo=True)
    box.insert("1.0", request["text"])
    box.grid(sticky="nsew", padx=12)
    choices = tk.Frame(window)
    choices.grid(sticky="w", padx=12, pady=6)
    ticked: dict = {}

    def refresh(_event=None) -> None:
        found = corrections(request["text"], box.get("1.0", "end"))
        if found == list(ticked):
            return
        old = {pair: tick.get() for pair, tick in ticked.items()}
        ticked.clear()
        for child in choices.winfo_children():
            child.destroy()
        for pair in dict.fromkeys(found):
            # Off by default: "there" fixed to "their" once must not become a rule.
            ticked[pair] = tk.BooleanVar(value=old.get(pair, False))
            tk.Checkbutton(
                choices, text=f"Always change \u201c{pair[0]}\u201d to \u201c{pair[1]}\u201d",
                variable=ticked[pair],
            ).pack(anchor="w")

    def save() -> None:
        refresh()
        learn = [pair for pair, tick in ticked.items() if tick.get()]
        text = " ".join(box.get("1.0", "end").split())
        print(json.dumps({"text": text, "learn": learn}))
        window.destroy()

    box.bind("<KeyRelease>", refresh)
    buttons = tk.Frame(window)
    buttons.grid(sticky="e", padx=12, pady=(0, 12))
    tk.Button(buttons, text="Cancel", command=window.destroy).pack(side="left", padx=6)
    tk.Button(buttons, text="Save", command=save).pack(side="left")
    box.focus_set()
    window.mainloop()


if __name__ == "__main__":
    main()
