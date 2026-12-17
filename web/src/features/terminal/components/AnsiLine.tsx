"use client";

import { Fragment } from "react";
import { parseAnsi } from "@/shared/lib/ansi";

interface AnsiLineProps {
  ansi: string;
  onTagClick?: (tag: string) => void;
  onNickClick?: (nick: string) => void;
  onPostClick?: (seqId: number) => void;
}

const CLICKABLE_RE =
  /(#[a-zA-Z][a-zA-Z0-9_-]{0,31}|#\d+|@[a-zA-Z0-9][a-zA-Z0-9-]{1,31})/g;
const TAG_RE = /^#([a-zA-Z][a-zA-Z0-9_-]{0,31})$/;
const POST_ID_RE = /^#(\d+)$/;
const NICK_RE = /^@([a-zA-Z0-9][a-zA-Z0-9-]{1,31})$/;

export function AnsiLine({ ansi, onTagClick, onNickClick, onPostClick }: AnsiLineProps) {
  const segments = parseAnsi(ansi);

  return (
    <div className="min-h-[1.35rem] whitespace-pre-wrap break-words leading-relaxed">
      {segments.map((seg, segIdx) => {
        if (!onTagClick && !onNickClick && !onPostClick) {
          return (
            <span key={segIdx} className={seg.className}>
              {seg.text}
            </span>
          );
        }

        const pieces = seg.text.split(CLICKABLE_RE);
        return (
          <span key={segIdx} className={seg.className}>
            {pieces.map((piece, pIdx) => {
              if (!piece) return null;

              const postMatch = POST_ID_RE.exec(piece);
              if (postMatch && onPostClick) {
                const seqId = Number.parseInt(postMatch[1]!, 10);
                return (
                  <button
                    key={pIdx}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onPostClick(seqId);
                    }}
                    className="cursor-pointer rounded-sm hover:bg-amber-400/15 hover:underline"
                  >
                    {piece}
                  </button>
                );
              }

              const tagMatch = TAG_RE.exec(piece);
              if (tagMatch && onTagClick) {
                const tag = tagMatch[1]!;
                return (
                  <button
                    key={pIdx}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onTagClick(tag);
                    }}
                    className="cursor-pointer rounded-sm hover:bg-cyan-500/15 hover:underline"
                  >
                    {piece}
                  </button>
                );
              }

              const nickMatch = NICK_RE.exec(piece);
              if (nickMatch && onNickClick) {
                const nick = nickMatch[1]!;
                return (
                  <button
                    key={pIdx}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onNickClick(nick);
                    }}
                    className="cursor-pointer rounded-sm hover:bg-emerald-500/15 hover:underline"
                  >
                    {piece}
                  </button>
                );
              }

              return <Fragment key={pIdx}>{piece}</Fragment>;
            })}
          </span>
        );
      })}
    </div>
  );
}
