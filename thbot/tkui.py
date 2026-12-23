"""Small reusable Tk controls for the launcher (plain ttk widgets, the native look; no custom drawing).

- `Option(key, label, help)`: one choice: the value stored in the settings, the words the player sees, and one
  plain sentence on what it does (`help` may be a function returning the sentence, for a description that
  depends on other settings).
- `ChoiceRow`: a label and a read-only dropdown of options. The chosen option's description is shown under the
  row (`desc=True`, for the few main settings) or on a shared help line while the row is hovered or changed
  (advanced settings). An option whose key is `CUSTOM` shows a number entry next to the dropdown.
- `CheckRow`, `TextRow`: a checkbox and a short text entry with the same hover help.

Nothing here knows about the puzzle: the launcher passes the options, and gets `on_change(key, number)` back.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

CUSTOM = "custom"


@dataclass(frozen=True)
class Option:
    key: object
    label: str
    help: str | Callable[[], str] = ""

    def text(self) -> str:
        return self.help() if callable(self.help) else self.help


class _Hover:
    def _hover_bind(self, widgets, help_var, text: Callable[[], str]):
        if help_var is None:
            return
        for w in widgets:
            w.bind("<Enter>", lambda e: help_var.set(text()), add="+")


class ChoiceRow(_Hover):
    """`row` and `row + 1` (with `desc`) of `parent`'s grid: label | dropdown | [number entry, unit]."""

    def __init__(self, tk, ttk, parent, row: int, label: str, options, value, on_change, desc: bool = False,
                 help_var=None, custom: tuple | None = None, width: int = 26, wrap: int = 330):
        self.options, self.on_change, self.help_var = list(options), on_change, help_var
        self.custom = custom                                   # (unit, low, high, current number or None)
        self.lbl = ttk.Label(parent, text=label)
        self.lbl.grid(row=row, column=0, sticky="w", padx=(8, 4), pady=2)
        self.var = tk.StringVar(value=self.label_of(value))
        self.cb = ttk.Combobox(parent, textvariable=self.var, values=[o.label for o in self.options],
                               state="readonly", width=width)
        self.cb.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        self.cb.bind("<<ComboboxSelected>>", self._selected)
        self.num = self.unit = self.numvar = None
        if custom is not None:
            unit, self.lo, self.hi, cur = custom
            self.numvar = tk.StringVar(value="" if cur is None else f"{float(cur):g}")
            self.num = ttk.Entry(parent, textvariable=self.numvar, width=7)
            self.num.grid(row=row, column=2, sticky="w", padx=(2, 2), pady=2)
            self.unit = ttk.Label(parent, text=unit)
            self.unit.grid(row=row, column=3, sticky="w", padx=(0, 8), pady=2)
            self.numvar.trace_add("write", self._typed)
        self.desc = None
        if desc:
            self.desc_var = tk.StringVar()
            self.desc = ttk.Label(parent, textvariable=self.desc_var, foreground="#555", wraplength=wrap,
                                  justify="left")
            self.desc.grid(row=row + 1, column=0, columnspan=4, sticky="w", padx=(18, 8), pady=(0, 4))
        self._hover_bind([self.lbl, self.cb] + ([self.num] if self.num is not None else []), help_var, self.describe)
        self.disabled_why = ""
        self.refresh()

    # -- values ----------------------------------------------------------------------------------
    def label_of(self, key) -> str:
        for o in self.options:
            if o.key == key:
                return o.label
        return self.options[0].label

    @property
    def key(self):
        lab = self.var.get()
        return next((o.key for o in self.options if o.label == lab), self.options[0].key)

    @property
    def option(self) -> Option:
        k = self.key
        return next(o for o in self.options if o.key == k)

    def number(self):
        """The custom number when it is valid, else None."""
        if self.numvar is None:
            return None
        try:
            v = float(self.numvar.get().strip())
        except ValueError:
            return None
        return v if self.lo <= v <= self.hi else None

    def set(self, key, number=None) -> None:
        self.var.set(self.label_of(key))
        if self.numvar is not None and number is not None:
            self.numvar.set(f"{float(number):g}")
        self.refresh()

    # -- display ---------------------------------------------------------------------------------
    def describe(self) -> str:
        if self.disabled_why:
            return self.disabled_why
        text = self.option.text()
        if self.key == CUSTOM and self.number() is None and self.numvar is not None:
            text += f" Enter a number from {self.lo:g} to {self.hi:g}."
        return text

    def refresh(self) -> None:
        if self.num is not None:
            if self.key == CUSTOM:
                self.num.grid()
                self.unit.grid()
            else:
                self.num.grid_remove()
                self.unit.grid_remove()
        if self.desc is not None:
            self.desc_var.set(self.describe())

    def set_enabled(self, on: bool, why: str = "") -> None:
        self.cb.config(state="readonly" if on else "disabled")
        self.disabled_why = "" if on else why
        self.refresh()

    def _selected(self, _e=None):
        self.refresh()
        if self.help_var is not None:
            self.help_var.set(self.describe())
        self.on_change(self.key, self.number())

    def _typed(self, *_):
        if self.help_var is not None:
            self.help_var.set(self.describe())
        if self.key == CUSTOM and self.number() is not None:
            self.on_change(CUSTOM, self.number())


class CheckRow(_Hover):
    def __init__(self, tk, ttk, parent, row: int, label: str, value: bool, on_change, help: str = "",
                 help_var=None):
        self.var = tk.BooleanVar(value=bool(value))
        self.w = ttk.Checkbutton(parent, text=label, variable=self.var, command=lambda: on_change(self.var.get()))
        self.w.grid(row=row, column=0, columnspan=4, sticky="w", padx=8, pady=2)
        self._hover_bind([self.w], help_var, lambda: help)

    def set(self, value: bool) -> None:
        self.var.set(bool(value))


class TextRow(_Hover):
    def __init__(self, tk, ttk, parent, row: int, label: str, value: str, on_change, help: str = "",
                 help_var=None, width: int = 14):
        self.lbl = ttk.Label(parent, text=label)
        self.lbl.grid(row=row, column=0, sticky="w", padx=(8, 4), pady=2)
        self.var = tk.StringVar(value=value)
        self.w = ttk.Entry(parent, textvariable=self.var, width=width)
        self.w.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        self.var.trace_add("write", lambda *_: on_change(self.var.get().strip()))
        self._hover_bind([self.lbl, self.w], help_var, lambda: help)

    def set(self, value: str) -> None:
        self.var.set(value)
