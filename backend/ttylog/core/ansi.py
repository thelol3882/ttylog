"""Pure ANSI SGR formatter for curl/* terminal output."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
CYAN = "\x1b[36m"
BRIGHT_CYAN = "\x1b[96m"
GREEN = "\x1b[32m"
BRIGHT_GREEN = "\x1b[92m"
YELLOW = "\x1b[33m"
MAGENTA = "\x1b[35m"
RED = "\x1b[31m"
WHITE = "\x1b[97m"
GRAY = "\x1b[90m"

_TOKEN_RE = re.compile(r"(#[a-zA-Z0-9_-]{1,32}|@[a-zA-Z0-9_-]{2,32})")


@dataclass(frozen=True)
class AnsiPostItem:
    seq_id: int
    author_nick: str
    body: str
    created_at: datetime
    reply_to_seq_id: int | None = None
    reply_count: int = 0


@dataclass(frozen=True)
class AnsiProfileCard:
    nick: str
    bio: str
    created_at: datetime
    posts_count: int
    followers_count: int
    following_count: int
    subdomain_url: str


def highlight_body(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith("#"):
            return f"{CYAN}{token}{RESET}"
        return f"{MAGENTA}{BOLD}{token}{RESET}"

    return _TOKEN_RE.sub(_replace, text)


def format_timestamp(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%d %H:%M UTC")


def render_profile_ansi(profile: AnsiProfileCard, posts: list[AnsiPostItem]) -> str:
    lines: list[str] = []
    border = f"{GRAY}{'─' * 64}{RESET}"
    lines.append(border)
    lines.append(
        f"  {BRIGHT_GREEN}{BOLD}@{profile.nick}{RESET}  "
        f"{DIM}({profile.subdomain_url}){RESET}"
    )
    if profile.bio:
        lines.append(f"  {WHITE}{highlight_body(profile.bio)}{RESET}")
    else:
        lines.append(f"  {DIM}<no bio set>{RESET}")
    lines.append(
        f"  {GRAY}joined:{RESET} {format_timestamp(profile.created_at)}  "
        f"{GRAY}│{RESET} {YELLOW}{profile.posts_count}{RESET} posts  "
        f"{GRAY}│{RESET} {YELLOW}{profile.followers_count}{RESET} followers  "
        f"{GRAY}│{RESET} {YELLOW}{profile.following_count}{RESET} following"
    )
    lines.append(border)
    lines.append("")

    if not posts:
        lines.append(f"  {DIM}No posts yet.{RESET}")
    else:
        lines.append(f"  {BOLD}{BRIGHT_CYAN}RECENT TRANSMISSIONS{RESET}")
        lines.append("")
        for item in posts:
            lines.extend(_format_post_lines(item))
    lines.append("")
    lines.append(f"  {DIM}ttylog bbs :: open {profile.subdomain_url} in a browser for interactive TTY{RESET}")
    lines.append("")
    return "\n".join(lines)


def render_feed_ansi(
    posts: list[AnsiPostItem],
    *,
    tag: str | None = None,
    base_url: str,
) -> str:
    lines: list[str] = []
    border = f"{GRAY}{'─' * 64}{RESET}"
    header = f"  {BRIGHT_GREEN}{BOLD}TTYLOG // BBS FEED{RESET}"
    if tag:
        header += f"  {CYAN}#{tag}{RESET}"
    lines.append(border)
    lines.append(header)
    lines.append(border)
    lines.append("")

    if not posts:
        lines.append(f"  {DIM}Feed is quiet. Be the first to transmit.{RESET}")
    else:
        for item in posts:
            lines.extend(_format_post_lines(item))

    lines.append("")
    lines.append(f"  {DIM}curl {base_url} :: interactive shell at {base_url}{RESET}")
    lines.append("")
    return "\n".join(lines)


def render_not_found_ansi(nick: str) -> str:
    return (
        f"{RED}{BOLD}ERR 404{RESET} {GRAY}::{RESET} "
        f"handle {MAGENTA}@{nick}{RESET} not found on ttylog.\n"
    )


def _format_post_lines(item: AnsiPostItem) -> list[str]:
    reply_badge = f" {GRAY}↳ #{item.reply_to_seq_id}{RESET}" if item.reply_to_seq_id else ""
    replies_info = f"  {DIM}[{item.reply_count} replies]{RESET}" if item.reply_count > 0 else ""
    header = (
        f"  {YELLOW}#{item.seq_id}{RESET} "
        f"{BRIGHT_GREEN}{BOLD}@{item.author_nick}{RESET}"
        f"{reply_badge}  "
        f"{GRAY}{format_timestamp(item.created_at)}{RESET}"
        f"{replies_info}"
    )
    body = f"    {WHITE}{highlight_body(item.body)}{RESET}"
    return [header, body, ""]
