"""
A small window for listing names. Runs as its own process: reads the names as
JSON on stdin and writes the new list to stdout.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    import tkinter as tk

    names = json.loads(sys.stdin.read())["names"]
    window = tk.Tk()
    window.title("My names")
    window.attributes("-topmost", True)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    help_text = (
        "People, places and products that Locivox should listen for, one on each line. "
        "Write people's full names, in Latin letters: first names and surnames are then "
        "recognised on their own too."
    )
    tk.Label(window, text=help_text, wraplength=400, justify="left").grid(
        sticky="w", padx=12, pady=(12, 4)
    )
    box = tk.Text(window, width=50, height=10, font=("", 12), undo=True)
    box.insert("1.0", "\n".join(names))
    box.grid(sticky="nsew", padx=12)

    def save() -> None:
        lines = box.get("1.0", "end").splitlines()
        print(json.dumps({"names": [" ".join(x.split()) for x in lines if x.strip()]}))
        window.destroy()

    buttons = tk.Frame(window)
    buttons.grid(sticky="e", padx=12, pady=12)
    tk.Button(buttons, text="Cancel", command=window.destroy).pack(side="left", padx=6)
    tk.Button(buttons, text="Save", command=save).pack(side="left")
    box.focus_set()
    window.mainloop()


if __name__ == "__main__":
    main()
