"use client";

import { Fragment } from "react";
import { parseAnsi } from "@/shared/lib/ansi";

interface AnsiLineProps {
  ansi: string;
  onTagClick?: (tag: string) => void;
  onNickClick?: (nick: string) => void;
}

const CLICKABLE_RE = /(#[a-zA-Z][a-zA-Z0-9_-]{0,31}|@[a-zA-Z0-9][a-zA-Z0-9-]{1,31})/g;

export function AnsiLine({ ansi, onTagClick, onNickClick }: AnsiLineProps) {
  const segments = parseAnsi(ansi);

  return (
    <div className="min-h-[1.35rem] whitespace-pre-wrap break-words leading-relaxed">
      {segments.map((seg, segIdx) => {
        if (!onTagClick && !onNickClick) {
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
              if (piece.startsWith("#") && onTagClick) {
                const tag = piece.slice(1);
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
              if (piece.startsWith("@") && onNickClick) {
                const nick = piece.slice(1);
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
