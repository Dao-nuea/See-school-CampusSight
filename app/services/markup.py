"""Hide reasoning-box markers emitted by some free Zhipu vision models."""
from __future__ import annotations

_VISIBLE_TAGS = (
    "<|begin_of_box|>",
    "<|end_of_box|>",
    "<think>",
    "</think>",
    "<answer>",
    "</answer>",
)


class VisibleTextFilter:
    """Strip model reasoning/markup while keeping normal streamed text.

    Special tokens may arrive split across SSE chunks, so a short suffix is
    held until it is clear whether it is a complete marker.
    """

    def __init__(self) -> None:
        self.buffer = ""
        self.in_think = False

    @staticmethod
    def _partial_suffix(text: str, tag: str) -> int:
        max_k = min(len(text), len(tag) - 1)
        for k in range(max_k, 0, -1):
            if text.endswith(tag[:k]):
                return k
        return 0

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self.buffer += chunk
        visible: list[str] = []

        while self.buffer:
            if self.in_think:
                end = self.buffer.find("</think>")
                if end == -1:
                    keep = self._partial_suffix(self.buffer, "</think>")
                    self.buffer = self.buffer[-keep:] if keep else ""
                    break
                self.buffer = self.buffer[end + len("</think>"):]
                self.in_think = False
                continue

            earliest = -1
            earliest_tag = ""
            for tag in _VISIBLE_TAGS:
                pos = self.buffer.find(tag)
                if pos != -1 and (earliest == -1 or pos < earliest):
                    earliest = pos
                    earliest_tag = tag

            if earliest == -1:
                break
            if earliest > 0:
                visible.append(self.buffer[:earliest])
                self.buffer = self.buffer[earliest:]

            if earliest_tag == "<think>":
                self.buffer = self.buffer[len("<think>"):]
                self.in_think = True
            else:
                self.buffer = self.buffer[len(earliest_tag):]

        hold = 0
        for tag in _VISIBLE_TAGS:
            hold = max(hold, self._partial_suffix(self.buffer, tag))
        if hold:
            visible.append(self.buffer[:-hold])
            self.buffer = self.buffer[-hold:]
        else:
            visible.append(self.buffer)
            self.buffer = ""

        return "".join(visible)

    def flush(self) -> str:
        """Return any non-marker remainder at end of stream."""
        if self.in_think:
            self.buffer = ""
            self.in_think = False
            return ""
        remainder = self.buffer
        self.buffer = ""
        # A leftover partial marker is not useful visible text.
        if any(tag.startswith(remainder) for tag in _VISIBLE_TAGS):
            return ""
        return remainder


def clean_visible_text(text: str) -> str:
    """Non-streaming convenience helper used by diagnostics/tests."""
    stream = VisibleTextFilter()
    cleaned = stream.feed(text) + stream.flush()
    return cleaned.strip()
