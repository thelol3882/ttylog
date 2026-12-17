"use client";

import { useEffect, useRef } from "react";

interface AsciiSnowOverlayProps {
  enabled: boolean;
}

interface Flake {
  x: number;
  y: number;
  speedY: number;
  driftAmp: number;
  driftFreq: number;
  phase: number;
  glyph: string;
  size: number;
  alpha: number;
  cyan: boolean;
}

const GLYPHS = ["·", "·", "*", "+", "°", "❄"];

export function AsciiSnowOverlay({ enabled }: AsciiSnowOverlayProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!enabled) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let flakes: Flake[] = [];

    const spawnFlake = (randomY: boolean): Flake => ({
      x: Math.random() * Math.max(width, 1),
      y: randomY ? Math.random() * Math.max(height, 1) : -16 - Math.random() * 40,
      speedY: 18 + Math.random() * 34,
      driftAmp: 10 + Math.random() * 22,
      driftFreq: 0.4 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2,
      glyph: GLYPHS[Math.floor(Math.random() * GLYPHS.length)] ?? "·",
      size: 11 + Math.floor(Math.random() * 5),
      alpha: 0.16 + Math.random() * 0.28,
      cyan: Math.random() < 0.28,
    });

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth || window.innerWidth;
      height = canvas.clientHeight || window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const targetCount = Math.min(68, Math.max(28, Math.floor(width / 24)));
      if (flakes.length === 0) {
        flakes = Array.from({ length: targetCount }, () => spawnFlake(true));
      } else if (flakes.length < targetCount) {
        while (flakes.length < targetCount) flakes.push(spawnFlake(true));
      } else if (flakes.length > targetCount) {
        flakes.length = targetCount;
      }
    };

    resize();
    window.addEventListener("resize", resize);

    let rafId = 0;
    let lastTs = performance.now();

    const frame = (ts: number) => {
      const dt = Math.min(0.05, (ts - lastTs) / 1000);
      lastTs = ts;
      const tSec = ts / 1000;

      ctx.clearRect(0, 0, width, height);
      ctx.textBaseline = "middle";
      ctx.textAlign = "center";

      for (const f of flakes) {
        f.y += f.speedY * dt;
        const x = f.x + Math.sin(tSec * f.driftFreq + f.phase) * f.driftAmp;

        if (f.y > height + 16) {
          f.y = -12;
          f.x = Math.random() * width;
        }

        ctx.font = `${f.size}px "JetBrains Mono", ui-monospace, monospace`;
        ctx.fillStyle = f.cyan
          ? `rgba(125, 211, 252, ${f.alpha})`
          : `rgba(226, 232, 240, ${f.alpha})`;
        ctx.fillText(f.glyph, x, f.y);
      }

      rafId = window.requestAnimationFrame(frame);
    };

    rafId = window.requestAnimationFrame(frame);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
    };
  }, [enabled]);

  if (!enabled) return null;

  return (
    <canvas
      ref={canvasRef}
      aria-hidden
      className="pointer-events-none absolute inset-0 z-10 h-full w-full"
    />
  );
}
