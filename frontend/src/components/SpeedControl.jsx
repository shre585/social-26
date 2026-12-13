import React from 'react';
import { Gauge, RotateCcw, Zap, CheckCircle2, AlertCircle, Loader2 } from 'lucide-react';

export const SPEED_PRESETS = [
  { speed: 0.25, label: '0.25x', mode: 'Ultra Slow Motion' },
  { speed: 0.5, label: '0.5x', mode: 'Slow Motion' },
  { speed: 0.75, label: '0.75x', mode: 'Slight Slow Motion' },
  { speed: 1.0, label: '1x', mode: 'Normal' },
  { speed: 1.25, label: '1.25x', mode: 'Slight Fast' },
  { speed: 1.5, label: '1.5x', mode: 'Fast' },
  { speed: 2.0, label: '2x', mode: 'Double Speed' },
  { speed: 3.0, label: '3x', mode: 'Triple Speed' },
  { speed: 4.0, label: '4x', mode: 'Maximum Fast' },
];

export function getSpeedModeName(speed) {
  const rounded = Math.round(Number(speed) * 100) / 100;
  const match = SPEED_PRESETS.find(p => Math.abs(p.speed - rounded) < 0.005);
  if (match) return match.mode;
  return rounded < 1.0 ? 'Custom Slow Motion' : 'Custom Fast Speed';
}

export function formatDurationCompact(seconds) {
  const s = Number(seconds || 0);
  if (!Number.isFinite(s) || s <= 0) return '0.0s';
  if (s < 60) return `${s.toFixed(1)}s`;
  const mins = Math.floor(s / 60);
  const rem = (s % 60).toFixed(1);
  return `${mins}m ${rem}s`;
}

export default function SpeedControl({
  speed = 1.0,
  onSpeedChange,
  preservePitch = true,
  onPreservePitchChange,
  originalDuration = 0,
  appliedSpeed = 1.0,
  appliedDuration = null,
  onApplySpeed,
  onResetSpeed,
  isApplying = false,
  applyLabel = 'Apply Speed',
  statusMessage = '',
  errorMessage = '',
  showApplyButton = true,
  compact = false,
  title = 'Playback & Export Speed Control',
}) {
  const numericSpeed = Math.min(4.0, Math.max(0.25, Number(speed) || 1.0));
  const expectedDuration = originalDuration > 0 ? originalDuration / numericSpeed : 0;
  const modeName = getSpeedModeName(numericSpeed);

  const handleSliderChange = (e) => {
    const val = Math.round(parseFloat(e.target.value) * 100) / 100;
    onSpeedChange && onSpeedChange(val);
  };

  const handleReset = () => {
    onSpeedChange && onSpeedChange(1.0);
    if (onResetSpeed) {
      onResetSpeed();
    }
  };

  return (
    <div style={{
      border: '2px solid var(--border)',
      borderRadius: '14px',
      padding: compact ? '0.9rem' : '1.15rem',
      background: 'var(--color-foam)',
      boxShadow: '3px 3px 0 var(--border)',
    }}>
      {/* Header */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.5rem',
        marginBottom: '0.85rem',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
          <Gauge size={18} color="var(--color-caramel)" />
          <span style={{ fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: compact ? '0.92rem' : '1rem' }}>
            {title}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
          <span className="brutal-badge" style={{
            backgroundColor: Math.abs(numericSpeed - 1.0) < 0.01 ? 'var(--color-latte)' : 'var(--color-caramel)',
            color: Math.abs(numericSpeed - 1.0) < 0.01 ? 'var(--color-espresso)' : '#FFFBF3',
            fontSize: '0.75rem',
            textTransform: 'none',
          }}>
            {numericSpeed}x • {modeName}
          </span>

          {appliedSpeed && Math.abs(appliedSpeed - 1.0) >= 0.01 && (
            <span className="brutal-badge" style={{
              backgroundColor: 'var(--color-matcha)',
              color: '#1D110B',
              fontSize: '0.72rem',
              textTransform: 'none',
            }}>
              Rendered: {appliedSpeed}x
            </span>
          )}
        </div>
      </div>

      {/* Preset Buttons */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(76px, 1fr))',
        gap: '0.4rem',
        marginBottom: '0.85rem',
      }}>
        {SPEED_PRESETS.map((preset) => {
          const isSelected = Math.abs(numericSpeed - preset.speed) < 0.01;
          return (
            <button
              key={preset.speed}
              type="button"
              disabled={isApplying}
              onClick={() => onSpeedChange && onSpeedChange(preset.speed)}
              title={`${preset.label} — ${preset.mode}`}
              className={`brutal-btn ${isSelected ? '' : 'brutal-btn-secondary'}`}
              style={{
                padding: '0.35rem 0.45rem',
                fontSize: '0.78rem',
                borderWidth: '2px',
                boxShadow: isSelected ? '3px 3px 0 var(--border)' : '1px 1px 0 var(--border)',
                flexDirection: 'column',
                gap: '1px',
                lineHeight: 1.15,
              }}
            >
              <span style={{ fontWeight: 800 }}>{preset.label}</span>
              <span style={{ fontSize: '0.62rem', opacity: 0.85, fontWeight: 600 }}>
                {preset.mode.split(' ').slice(0, 2).join(' ')}
              </span>
            </button>
          );
        })}
      </div>

      {/* Custom Speed Slider */}
      <div style={{ marginBottom: '0.85rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.3rem', fontSize: '0.82rem' }}>
          <label style={{ fontWeight: 700, color: 'var(--text)' }}>
            Custom Speed Slider (0.25x – 4x)
          </label>
          <span style={{ fontWeight: 800, color: 'var(--color-caramel)' }}>
            {numericSpeed.toFixed(2).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1')}x
          </span>
        </div>
        <input
          type="range"
          min="0.25"
          max="4"
          step="0.05"
          value={numericSpeed}
          disabled={isApplying}
          onChange={handleSliderChange}
          aria-label="Custom speed slider"
          style={{ width: '100%', accentColor: 'var(--color-caramel)', height: '6px', cursor: 'pointer' }}
        />
      </div>

      {/* Duration Comparison & Pitch Toggle */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
        gap: '0.6rem',
        marginBottom: '0.85rem',
      }}>
        <div style={{
          padding: '0.5rem 0.7rem',
          borderRadius: '10px',
          border: '1.5px solid var(--border)',
          background: 'var(--card-bg)',
        }}>
          <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
            Original Duration
          </div>
          <div style={{ fontSize: '0.98rem', fontWeight: 800 }}>
            {originalDuration > 0 ? formatDurationCompact(originalDuration) : 'N/A'}
          </div>
        </div>

        <div style={{
          padding: '0.5rem 0.7rem',
          borderRadius: '10px',
          border: '1.5px solid var(--border)',
          background: 'var(--card-bg)',
        }}>
          <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
            Expected Duration ({numericSpeed}x)
          </div>
          <div style={{ fontSize: '0.98rem', fontWeight: 800, color: 'var(--color-caramel)' }}>
            {expectedDuration > 0 ? formatDurationCompact(expectedDuration) : 'N/A'}
          </div>
        </div>

        {appliedDuration !== null && appliedDuration > 0 && (
          <div style={{
            padding: '0.5rem 0.7rem',
            borderRadius: '10px',
            border: '1.5px solid var(--border)',
            background: 'var(--card-bg)',
          }}>
            <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
              FFprobe Verified
            </div>
            <div style={{ fontSize: '0.98rem', fontWeight: 800, color: 'var(--color-matcha)' }}>
              {formatDurationCompact(appliedDuration)}
            </div>
          </div>
        )}
      </div>

      {/* Pitch Preservation & Action Buttons */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.65rem',
      }}>
        {onPreservePitchChange && (
          <label style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '0.4rem',
            fontSize: '0.82rem',
            fontWeight: 700,
            cursor: 'pointer',
            userSelect: 'none',
          }}>
            <input
              type="checkbox"
              checked={preservePitch}
              disabled={isApplying}
              onChange={(e) => onPreservePitchChange(e.target.checked)}
              style={{ width: '16px', height: '16px', accentColor: 'var(--color-caramel)' }}
            />
            <span>Preserve Audio Pitch (atempo)</span>
          </label>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginLeft: 'auto' }}>
          <button
            type="button"
            onClick={handleReset}
            disabled={isApplying}
            className="brutal-btn brutal-btn-secondary"
            style={{ padding: '0.4rem 0.8rem', fontSize: '0.8rem', borderWidth: '2px', boxShadow: '2px 2px 0 var(--border)' }}
          >
            <RotateCcw size={14} />
            <span>Reset to 1x</span>
          </button>

          {showApplyButton && onApplySpeed && (
            <button
              type="button"
              onClick={() => onApplySpeed(numericSpeed, preservePitch)}
              disabled={isApplying}
              className="brutal-btn"
              style={{ padding: '0.42rem 0.95rem', fontSize: '0.82rem', borderWidth: '2px', boxShadow: '3px 3px 0 var(--border)' }}
            >
              {isApplying ? <Loader2 size={14} className="spin" /> : <Zap size={14} fill="#FFFBF3" />}
              <span>{isApplying ? 'Processing FFmpeg...' : applyLabel}</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress / Feedback States */}
      {isApplying && (
        <div style={{
          marginTop: '0.75rem',
          padding: '0.55rem 0.75rem',
          borderRadius: '8px',
          border: '1.5px solid var(--border)',
          background: 'var(--color-latte)',
          fontSize: '0.8rem',
          fontWeight: 700,
          color: 'var(--color-espresso)',
        }}>
          ⏳ Rendering {numericSpeed}x speed with FFmpeg (setpts + chained atempo) and verifying duration via ffprobe...
        </div>
      )}

      {statusMessage && !isApplying && (
        <div style={{
          marginTop: '0.75rem',
          padding: '0.55rem 0.75rem',
          borderRadius: '8px',
          border: '1.5px solid var(--border)',
          background: 'rgba(159, 184, 138, 0.25)',
          fontSize: '0.8rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '0.4rem',
        }}>
          <CheckCircle2 size={15} color="var(--color-matcha)" />
          <span>{statusMessage}</span>
        </div>
      )}

      {errorMessage && !isApplying && (
        <div style={{
          marginTop: '0.75rem',
          padding: '0.55rem 0.75rem',
          borderRadius: '8px',
          border: '1.5px solid var(--border)',
          background: 'var(--color-blush)',
          color: '#1D110B',
          fontSize: '0.8rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '0.4rem',
        }}>
          <AlertCircle size={15} color="#B8473F" />
          <span>{errorMessage}</span>
        </div>
      )}
    </div>
  );
}
