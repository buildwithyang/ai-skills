"""Interactive global installer. Print selected source indices to the shell."""

import curses
import os
import sys


def select(screen):
    screen.keypad(True)
    if hasattr(curses, "set_escdelay"):
        curses.set_escdelay(150)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    paths = sys.argv[1:]
    order = sorted(range(len(paths)), key=lambda i: paths[i])
    chosen = set()
    cursor = top = 0
    while True:
        height, width = screen.getmaxyx()
        if height < 5 or width < 30:
            raise SystemExit("Terminal too small. Use at least 30 columns and 5 rows.")
        rows = height - 3
        top = max(0, min(top, cursor))
        top = max(top, cursor - rows + 1)
        screen.erase()
        screen.addnstr(0, 0, f"Install skills  |  {len(chosen)} selected  |  {cursor + 1}/{len(order)}", width - 1, curses.A_BOLD)
        for row, pos in enumerate(range(top, min(top + rows, len(order))), 1):
            i = order[pos]
            category, _, name = paths[i].split("/")
            mark = "x" if i in chosen else " "
            label = f" [{mark}] {name}  ({category})"
            screen.addnstr(row, 0, label, width - 1, curses.A_REVERSE if pos == cursor else 0)
        note = "get-to-the-point also changes Claude style and Codex rules" if paths[order[cursor]].endswith("/get-to-the-point") else "Unchecked skills stay unchanged"
        screen.addnstr(height - 2, 0, note, width - 1)
        screen.addnstr(height - 1, 0, "Up/Down: move  Space: toggle  a: all/none  Enter: install  q: cancel", width - 1, curses.A_BOLD)
        key = screen.getch()
        # Some terminals send normal-mode arrows even with keypad mode enabled.
        if key == 27:
            screen.nodelay(True)
            if screen.getch() == ord("["):
                key = {ord("A"): curses.KEY_UP, ord("B"): curses.KEY_DOWN}.get(screen.getch(), 27)
            screen.nodelay(False)
        if key in (curses.KEY_UP, ord("k")):
            cursor = (cursor - 1) % len(order)
        elif key in (curses.KEY_DOWN, ord("j")):
            cursor = (cursor + 1) % len(order)
        elif key == ord(" "):
            chosen.symmetric_difference_update([order[cursor]])
        elif key == ord("a"):
            chosen = set() if len(chosen) == len(order) else set(order)
        elif key in (10, 13, curses.KEY_ENTER):
            return sorted(chosen)
        elif key in (27, ord("q")):
            return []


if __name__ == "__main__":
    # stdout is captured by Bash. Draw the menu on the terminal via stderr.
    result = os.dup(1)
    os.dup2(2, 1)
    if len(sys.argv) == 1:
        raise SystemExit("No skills found.")
    try:
        indices = curses.wrapper(select)
    except KeyboardInterrupt:
        indices = []
    except curses.error as error:
        raise SystemExit(f"Cannot open terminal menu: {error}")
    os.write(result, " ".join(map(str, indices)).encode())
