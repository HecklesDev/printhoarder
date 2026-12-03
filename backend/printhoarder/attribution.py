"""Explicit attribution from model metadata and labeled text."""
import re

from pydantic import BaseModel, Field


class Attribution(BaseModel):
    creators: list[str] = Field(default_factory=list)
    licenses: list[str] = Field(default_factory=list)

    def record(self, key: str, text: str) -> None:
        key = key.strip().casefold()
        if key in ("designer", "author", "creator"):
            values = self.creators
        elif key in ("license", "licence", "licenseterms", "spdx-license-identifier"):
            values = self.licenses
        else:
            return
        value = text.strip()
        if value and len(value) <= 4096 and len(values) < 32 and value not in values:
            values.append(value)

    def labeled_text(self, raw: bytes) -> None:
        # Keep punctuation inside license terms unless another labeled field follows.
        for part in re.split(rb"[\r\n]|[;|](?=\s*(?:author|creator|designer|licen[cs]e|licenseterms|spdx-license-identifier)\s*[:=])", raw, flags=re.I):
            match = re.fullmatch(rb"([A-Za-z-]+)\s*[:=](.+)", part.strip())
            if match:
                try:
                    self.record(match[1].decode("ascii"), match[2].decode("utf-8"))
                except UnicodeDecodeError:
                    continue
