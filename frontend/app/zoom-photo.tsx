import { Button } from '../components/ui/button';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Maximize, Minus, Plus } from 'lucide-react';
import { Box, View, fit, geometry, maxZoom, pickBox } from './photo-geometry';

type Point = { x: number; y: number };
function gesture(points: Map<number, Point>) {
  const [a, b = a] = Array.from(points.values());
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, distance: Math.hypot(a.x - b.x, a.y - b.y) };
}

// A pending press yields to a drag. Once active, ignore finger drift until
// release or a second pointer starts a pinch.
export function touchComparison(onHold?: (active: boolean) => void) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let active = false;
  function end() {
    clearTimeout(timer);
    timer = undefined;
    if (active) {
      active = false;
      onHold?.(false);
    }
  }
  return {
    start(cancelTap: () => void) {
      end();
      if (!onHold) return;
      timer = setTimeout(() => {
        active = true;
        cancelTap();
        onHold(true);
      }, 320);
    },
    move(distance: number) {
      if (active || distance < 9) return false;
      end();
      return true;
    },
    end,
  };
}

export type Target = { box: Box; number: string; label: string };
type Props = {
  onHold?: (active: boolean) => void;
  fullscreen: boolean;
  children: React.ReactNode;
  targets: Target[];
  select: (target: Target) => void;
  src: string;
  alt: string;
  km: boolean;
  onError: () => void;
  box?: Box;
  marked: boolean;
  view: View | null;
  change: (v: View) => void;
  reset: () => void;
};

export default function ZoomPhoto({
  onHold,
  src,
  alt,
  km,
  onError,
  box,
  marked,
  view,
  change: saveView,
  reset,
  targets,
  select,
  children,
  fullscreen,
}: Props) {
  const stage = useRef<HTMLDivElement>(null);
  const tap = useRef<Point | null>(null);
  const pointers = useRef(new Map<number, Point>());
  const hold = useMemo(() => touchComparison(onHold), [onHold]);
  useEffect(() => {
    const points = pointers.current;
    function cancel() {
      points.clear();
      tap.current = null;
      hold.end();
    }
    window.addEventListener('blur', cancel);
    document.addEventListener('visibilitychange', cancel);
    return () => {
      window.removeEventListener('blur', cancel);
      document.removeEventListener('visibilitychange', cancel);
      cancel();
    };
  }, [hold]);
  const [size, setSize] = useState({ w: 1, h: 1 });
  const [ratio, setRatio] = useState(1);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width: w, height: h } = entry.contentRect;
      if (w && h) setSize({ w, h });
    });
    observer.observe(stage.current!);
    return () => observer.disconnect();
  }, []);
  const layout = geometry(size.w, size.h, ratio);
  // Store pan offsets relative to the fitted image so resizing preserves the focal point.
  function change(v: View) {
    saveView({ z: v.z, x: v.x / layout.width, y: v.y / layout.height });
  }
  const current = view
    ? layout.bound({ z: view.z, x: view.x * layout.width, y: view.y * layout.height })
    : box
      ? layout.focus(box)
      : fit;
  const { z, x, y } = current;
  const zoom = (factor: number) => change(layout.move(current, factor));
  useEffect(() => {
    const el = stage.current!;
    function wheel(e: WheelEvent) {
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const delta = e.deltaY * (e.deltaMode === 1 ? 16 : 1);
      change(
        layout.move(
          current,
          Math.exp(-delta * 0.002),
          e.clientX - rect.left - size.w / 2,
          e.clientY - rect.top - size.h / 2,
        ),
      );
    }
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, [current, layout, change, size]);

  const points = pointers.current;
  function finish(id: number) {
    if (points.delete(id)) hold.end();
  }
  const canvas = useRef<HTMLDivElement>(null);
  function pick(x: number, y: number, fallback?: Target) {
    const rect = canvas.current!.getBoundingClientRect();
    const hit = pickBox(targets, (x - rect.left) / rect.width, (y - rect.top) / rect.height, box) || fallback;
    if (hit) {
      change(current);
      select(hit);
    }
  }
  return (
    <>
      <div
        className="peekStage"
        data-fit={z === 1}
        tabIndex={0}
        ref={stage}
        style={{ cursor: z > 1 ? 'grab' : 'zoom-in' }}
        aria-label={
          fullscreen
            ? km
              ? 'ប្រើព្រួញឆ្វេង និងស្តាំដើម្បីមើលចំណុចខូច។ ចុច Esc ដើម្បីចាកចេញពីអេក្រង់ពេញ។'
              : 'Use left and right arrows to review damage, Escape to exit fullscreen.'
            : km
              ? 'ប្រើព្រួញដើម្បីផ្លាស់ទីរូបភាព'
              : 'Image viewer. Use plus and minus to zoom, arrow keys to pan.'
        }
        role="group"
        onKeyDown={(e) => {
          const steps: Record<string, Point> = {
            ArrowUp: { x: 0, y: 48 },
            ArrowDown: { x: 0, y: -48 },
            ArrowLeft: { x: 48, y: 0 },
            ArrowRight: { x: -48, y: 0 },
          };
          const step = steps[e.key];
          if (step && z > 1) change(layout.move(current, 1, 0, 0, step.x, step.y));
          else if (e.key === '+' || e.key === '=') zoom(1.5);
          else if (e.key === '-') zoom(1 / 1.5);
          else if (e.key === '0') reset();
          else return;
          e.preventDefault();
          e.stopPropagation();
        }}
        onContextMenu={(e) => {
          if (onHold) e.preventDefault();
        }}
        onDoubleClick={(e) => {
          if (!tap.current || e.target !== e.currentTarget) return;
          const rect = e.currentTarget.getBoundingClientRect();
          if (z > 1) reset();
          else
            change(
              layout.move(current, 2, e.clientX - rect.left - size.w / 2, e.clientY - rect.top - size.h / 2),
            );
        }}
        onPointerDown={(e) => {
          if (e.button !== 0 || points.size >= 2) return;
          tap.current = points.size ? null : { x: e.clientX, y: e.clientY };
          // The selected box disappears during comparison. Capture on the
          // persistent viewer so lifting outside the image still ends the hold.
          const compare = e.pointerType === 'touch' && onHold;
          (compare ? e.currentTarget : (e.target as Element)).setPointerCapture(e.pointerId);
          if (points.size) hold.end();
          else if (compare)
            hold.start(() => {
              tap.current = null;
            });
          points.set(e.pointerId, { x: e.clientX, y: e.clientY });
        }}
        onPointerUp={(e) => {
          if (points.has(e.pointerId) && e.pointerType === 'touch' && onHold && tap.current && marked)
            pick(tap.current.x, tap.current.y);
          finish(e.pointerId);
        }}
        onPointerCancel={(e) => {
          tap.current = null;
          finish(e.pointerId);
        }}
        onLostPointerCapture={(e) => finish(e.pointerId)}
        onPointerMove={(e) => {
          if (!points.has(e.pointerId)) return;
          const distance = tap.current
            ? Math.hypot(e.clientX - tap.current.x, e.clientY - tap.current.y)
            : Infinity;
          if (e.pointerType === 'touch' && !hold.move(distance)) return;
          if (tap.current) {
            if (distance < 5) return;
            tap.current = null;
          }
          const before = gesture(points);
          points.set(e.pointerId, { x: e.clientX, y: e.clientY });
          const after = gesture(points);
          const rect = e.currentTarget.getBoundingClientRect();
          change(
            layout.move(
              current,
              before.distance ? after.distance / before.distance : 1,
              before.x - rect.left - size.w / 2,
              before.y - rect.top - size.h / 2,
              after.x - before.x,
              after.y - before.y,
            ),
          );
        }}
      >
        <div
          ref={canvas}
          className="peekCanvas"
          style={{
            width: layout.width * z,
            height: layout.height * z,
            transform: `translate(-50%,-50%) translate(${x}px,${y}px)`,
          }}
        >
          <img
            key={src}
            src={src}
            alt={alt}
            draggable={false}
            onError={onError}
            onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)}
          />
          {marked &&
            targets.map((target) => {
              const [l, t, w, h] = target.box;
              const label = (km ? 'ចំណុចខូច ' : 'Damage ') + target.number + ' · ' + target.label;
              return (
                <Button
                  type="button"
                  key={target.number}
                  className="peekBox"
                  aria-label={label}
                  title={box === target.box ? undefined : label}
                  aria-pressed={box === target.box}
                  style={{
                    left: l * 100 + '%',
                    top: t * 100 + '%',
                    width: w * 100 + '%',
                    height: h * 100 + '%',
                  }}
                  onClick={(e) => {
                    if (!e.detail) {
                      change(layout.focus(target.box));
                      return select(target);
                    }
                    if (!tap.current) return;
                    pick(e.clientX, e.clientY, target);
                  }}
                />
              );
            })}
          {marked && box && (
            <div
              className="peekHighlight"
              aria-hidden="true"
              style={{
                left: box[0] * 100 + '%',
                top: box[1] * 100 + '%',
                width: box[2] * 100 + '%',
                height: box[3] * 100 + '%',
              }}
            />
          )}
        </div>
      </div>
      <div className="peekTools">
        {children}
        <div className="peekZoom">
          <Button aria-label={km ? 'បង្រួម' : 'Zoom out'} disabled={z <= 1} onClick={() => zoom(1 / 1.5)}>
            <Minus size={17} />
          </Button>
          <span>{Math.round(z * 100)}%</span>
          <Button aria-label={km ? 'ពង្រីក' : 'Zoom in'} disabled={z >= maxZoom} onClick={() => zoom(1.5)}>
            <Plus size={17} />
          </Button>
          <Button onClick={reset}>
            <Maximize size={15} />
            {km ? 'មើលរូបពេញ' : 'Fit'}
          </Button>
        </div>
      </div>
    </>
  );
}
