"""LLM cleanup pass: paragraphing, headings, TL;DR."""
from __future__ import annotations

import logging
from typing import Any

import anthropic

log = logging.getLogger(__name__)

CLEANUP_PROMPT = """You're cleaning up a YouTube video transcript for archival reading.

Video metadata:
- Title: {title}
- Channel: {channel}
- URL: {url}

Your job:
1. Start with a TL;DR section: 3-6 bullet points capturing the core ideas
2. Break the transcript into logical sections with `## ` headings based on topic shifts
3. Within each section, use paragraph breaks every 3-6 sentences — no walls of text
4. Clean up obvious transcription artifacts: filler words ("um", "uh", "you know"), \
false starts, and repeated words. Fix homophones if context makes the right word obvious.
5. Preserve everything substantive: keep all names, numbers, technical terms, and \
arguments exactly as spoken. This is a CLEANED TRANSCRIPT, not a summary — do not \
paraphrase or condense the body.

Output format (raw markdown — no surrounding code fences, no preamble):

## TL;DR
- ...
- ...

## [First section heading]

[paragraphs]

## [Next section heading]

[paragraphs]

---

Raw transcript:
{transcript}
"""

CHUNK_PROMPT_SUFFIX = """

[Note: this is part {part} of {total}. Skip the TL;DR — \
just produce cleaned `## ` sections for this segment.]"""


SINGLE_PASS_CHAR_LIMIT = 100_000
CHUNK_CHAR_SIZE = 80_000


def _split_at_sentence(text: str, target: int) -> int:
    """Return an index near `target` that ends at a sentence boundary."""
    if target >= len(text):
        return len(text)
    for i in range(target, max(0, target - 800), -1):
        if text[i] == "." and (i + 1 == len(text) or text[i + 1] in " \n"):
            return i + 1
    return target


def _chunk(text: str, size: int = CHUNK_CHAR_SIZE) -> list[str]:
    chunks: list[str] = []
    i = 0
    while i < len(text):
        end = _split_at_sentence(text, min(i + size, len(text)))
        chunks.append(text[i:end].strip())
        i = end
    return chunks


def _call(client: anthropic.Anthropic, model: str, prompt: str) -> str:
    msg: Any = client.messages.create(
        model=model,
        max_tokens=16000,
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    if not text.strip():
        log.error("Claude returned empty response for model %s", model)
        raise RuntimeError("Claude returned empty response")
    return text


def cleanup(
    transcript: str,
    *,
    title: str,
    channel: str,
    url: str,
    model: str,
    api_key: str,
) -> str:
    client = anthropic.Anthropic(api_key=api_key, max_retries=3)

    # Escape braces in transcript to prevent KeyError in .format()
    safe_transcript = transcript.replace("{", "{{").replace("}", "}}")

    if len(transcript) <= SINGLE_PASS_CHAR_LIMIT:
        prompt = CLEANUP_PROMPT.format(
            title=title, channel=channel, url=url, transcript=safe_transcript
        )
        return _call(client, model, prompt).strip()

    log.info(
        "Transcript is %d chars, chunking into ~%dk parts",
        len(transcript),
        CHUNK_CHAR_SIZE // 1000,
    )
    chunks = _chunk(transcript)
    parts: list[str] = []
    for idx, ch in enumerate(chunks, 1):
        safe_ch = ch.replace("{", "{{").replace("}", "}}")
        base_prompt = CLEANUP_PROMPT.format(
            title=title, channel=channel, url=url, transcript=safe_ch
        )
        prompt = (
            base_prompt
            if idx == 1
            else base_prompt + CHUNK_PROMPT_SUFFIX.format(part=idx, total=len(chunks))
        )
        log.info("Cleanup chunk %d/%d", idx, len(chunks))
        parts.append(_call(client, model, prompt).strip())

    return "\n\n".join(parts)
