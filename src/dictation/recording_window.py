"""
A small window with all that Locivox wrote for one recording. Runs as its own process: reads
the text as JSON on stdin, and writes to stdout if it should be copied.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    import tkinter as tk

    request = json.loads(sys.stdin.read())
    window = tk.Tk()
    window.title("What Locivox wrote")
    window.attributes("-topmost", True)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    tk.Label(window, text=request["about"], wraplength=460, justify="left").grid(
        sticky="w", padx=12, pady=(12, 4)
    )
    box = tk.Text(window, width=60, height=10, wrap="word", font=("", 12))
    box.insert("1.0", request["text"])
    box.configure(state="disabled")
    box.grid(sticky="nsew", padx=12)

    def copy() -> None:
        print(json.dumps({"copy": True}))
        window.destroy()

    buttons = tk.Frame(window)
    buttons.grid(sticky="e", padx=12, pady=12)
    tk.Button(buttons, text="Copy", command=copy).pack(side="left", padx=6)
    tk.Button(buttons, text="Close", command=window.destroy).pack(side="left")
    window.mainloop()


if __name__ == "__main__":
    main()
