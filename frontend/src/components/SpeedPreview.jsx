import React, { useEffect, useRef } from 'react';
import { formatDurationCompact, getSpeedModeName } from './SpeedControl';

export default function SpeedPreview({
  src,
  poster,
  kind = 'video',
  speed = 1.0,
  renderedSpeed = 1.0,
  preservePitch = true,
  originalDuration = 0,
  aspectRatio = '16/9',
  maxWidth = '100%',
  width,
  height,
  trimmed = false,
}) {
  const mediaRef = useRef(null);

  const numericSpeed = Math.min(4.0, Math.max(0.25, Number(speed) || 1.0));
  const baseSpeed = Number(renderedSpeed) || 1.0;

  // If the underlying file is already FFmpeg-rendered at `baseSpeed`, adjust browser playbackRate
  // by the ratio so live preview never double-speeds an already-rendered clip.
  const effectiveBrowserRate = Math.min(16.0, Math.max(0.0625, numericSpeed / baseSpeed));
  const isSyncedToRendered = Math.abs(numericSpeed - baseSpeed) < 0.01;
  const expectedDuration = originalDuration > 0 ? originalDuration / numericSpeed : 0;

  useEffect(() => {
    const el = mediaRef.current;
    if (!el) return;
    try {
      el.playbackRate = effectiveBrowserRate;
      el.defaultPlaybackRate = effectiveBrowserRate;
      if ('preservesPitch' in el) el.preservesPitch = preservePitch;
      if ('mozPreservesPitch' in el) el.mozPreservesPitch = preservePitch;
      if ('webkitPreservesPitch' in el) el.webkitPreservesPitch = preservePitch;
    } catch (e) {
      // Ignore browser playbackRate restriction edge cases
    }
  }, [effectiveBrowserRate, preservePitch, src]);

  const handleLoadedMetadata = () => {
    const el = mediaRef.current;
    if (!el) return;
    el.playbackRate = effectiveBrowserRate;
    if ('preservesPitch' in el) el.preservesPitch = preservePitch;
  };

  if (!src) return null;

  return (
    <div style={{ maxWidth, width: '100%', margin: '0 auto' }}>
      <div style={{
        border: '2.5px solid var(--border)',
        borderRadius: '14px',
        overflow: 'hidden',
        boxShadow: '4px 4px 0 var(--border)',
        background: kind === 'audio' ? 'var(--color-foam)' : '#000',
        position: 'relative',
      }}>
        {/* Live Speed Overlay Badge */}
        <div style={{
          position: kind === 'audio' ? 'static' : 'absolute',
          top: '8px',
          left: '8px',
          zIndex: 4,
          padding: kind === 'audio' ? '0.5rem 0.75rem 0' : 0,
          display: 'flex',
          gap: '0.35rem',
          flexWrap: 'wrap',
        }}>
          <span className="brutal-badge" style={{
            fontSize: '0.68rem',
            padding: '0.15rem 0.5rem',
            backgroundColor: isSyncedToRendered ? 'var(--color-matcha)' : 'var(--color-caramel)',
            color: isSyncedToRendered ? '#1D110B' : '#FFFBF3',
            textTransform: 'none',
          }}>
            {numericSpeed}x • {isSyncedToRendered && baseSpeed !== 1.0 ? 'FFmpeg Rendered' : 'Live Preview'}
          </span>
        </div>

        {kind === 'audio' ? (
          <div style={{ padding: '0.75rem' }}>
            <audio
              ref={mediaRef}
              src={src}
              controls
              onLoadedMetadata={handleLoadedMetadata}
              style={{ width: '100%' }}
            />
          </div>
        ) : (
          <video
            ref={mediaRef}
            src={src}
            poster={poster || undefined}
            controls
            playsInline
            onLoadedMetadata={handleLoadedMetadata}
            style={{
              width: '100%',
              aspectRatio,
              objectFit: 'contain',
              display: 'block',
            }}
          />
        )}
      </div>

      {/* Info Footer */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        flexWrap: 'wrap',
        gap: '0.35rem',
        fontSize: '0.75rem',
        color: 'var(--text-muted)',
        marginTop: '0.45rem',
        padding: '0 4px',
      }}>
        <span>
          {width && height ? `${width}x${height} • ` : ''}
          {getSpeedModeName(numericSpeed)}
        </span>
        <span>
          {expectedDuration > 0 ? `Est. ${formatDurationCompact(expectedDuration)}` : ''}
          {trimmed ? ' • ⚠️ Platform max limit' : ''}
        </span>
      </div>
    </div>
  );
}
