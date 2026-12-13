import React from 'react';
import { Clock, Sparkles, Scissors } from 'lucide-react';

const TIMELINE_COLORS = [
  '#C98B5B',
  '#9FB88A',
  '#F4B9A0',
  '#E8D2B0',
  '#B8473F',
];

function formatTs(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${rem < 10 ? '0' : ''}${rem}`;
}

export default function TopicTimeline({
  clips = [],
  topics = [],
  scenes = [],
  totalDuration = 0,
  onSelectClip,
  selectedClipId = null,
}) {
  const effectiveDuration = totalDuration > 0
    ? totalDuration
    : Math.max(
        1,
        ...(clips || []).map(c => c.end || 0),
        ...(topics || []).map(t => t.end || 0)
      );

  const items = (clips && clips.length > 0)
    ? clips.map((c, i) => ({
        id: c.id,
        topic: c.topic,
        subtopic: c.subtopic,
        title: c.title,
        start: Number(c.start || 0),
        end: Number(c.end || 0),
        score: c.score || c.importance || 0.8,
        color: TIMELINE_COLORS[i % TIMELINE_COLORS.length],
      }))
    : (topics || []).map((t, i) => ({
        id: `topic_${i + 1}`,
        topic: t.topic || `Topic ${i + 1}`,
        subtopic: t.subtopic || '',
        title: t.title || t.topic || `Topic ${i + 1}`,
        start: Number(t.start || 0),
        end: Number(t.end || 0),
        score: t.importance || 0.8,
        color: TIMELINE_COLORS[i % TIMELINE_COLORS.length],
      }));

  if (items.length === 0) return null;

  return (
    <div className="brutal-card" style={{ padding: '1.5rem', marginBottom: '2.5rem' }}>
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.75rem',
        marginBottom: '1rem',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Scissors size={20} color="var(--color-caramel)" />
          <div>
            <h3 style={{ fontSize: '1.25rem', fontWeight: 800 }}>Detected Topic Timeline</h3>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
              Click any topic block to jump straight to its clip card and speed editor.
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <span className="brutal-badge brutal-badge-time" style={{ textTransform: 'none' }}>
            <Clock size={12} /> Total: {formatTs(effectiveDuration)}
          </span>
          {scenes && scenes.length > 0 && (
            <span className="brutal-badge brutal-badge-chip" style={{ textTransform: 'none' }}>
              <Sparkles size={12} /> {scenes.length} Scene Cuts
            </span>
          )}
        </div>
      </div>

      {/* Visual Timeline Bar */}
      <div style={{
        position: 'relative',
        height: '54px',
        background: 'var(--color-foam)',
        border: '2.5px solid var(--border)',
        borderRadius: '12px',
        overflow: 'hidden',
        boxShadow: '3px 3px 0 var(--border)',
        marginBottom: '1rem',
      }}>
        {/* Scene Cut Markers */}
        {(scenes || []).map((sc, idx) => {
          const leftPct = Math.min(99.5, Math.max(0.5, (sc / effectiveDuration) * 100));
          return (
            <div
              key={`sc-${idx}`}
              title={`Visual scene cut at ${sc.toFixed(1)}s`}
              style={{
                position: 'absolute',
                left: `${leftPct}%`,
                top: 0,
                bottom: 0,
                width: '2px',
                background: 'rgba(42, 24, 16, 0.25)',
                zIndex: 1,
                pointerEvents: 'none',
              }}
            />
          );
        })}

        {/* Topic Blocks */}
        {items.map((item) => {
          const leftPct = Math.max(0, Math.min(98, (item.start / effectiveDuration) * 100));
          const widthPct = Math.max(3, Math.min(100 - leftPct, ((item.end - item.start) / effectiveDuration) * 100));
          const isSelected = selectedClipId === item.id;

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectClip && onSelectClip(item.id)}
              title={`${item.topic}${item.subtopic ? ` — ${item.subtopic}` : ''} (${item.start.toFixed(1)}s - ${item.end.toFixed(1)}s)`}
              style={{
                position: 'absolute',
                left: `${leftPct}%`,
                width: `${widthPct}%`,
                top: '5px',
                bottom: '5px',
                backgroundColor: item.color,
                border: isSelected ? '3px solid var(--border)' : '2px solid var(--border)',
                borderRadius: '8px',
                cursor: 'pointer',
                zIndex: isSelected ? 4 : 2,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                padding: '0 6px',
                overflow: 'hidden',
                whiteSpace: 'nowrap',
                textOverflow: 'ellipsis',
                fontFamily: 'var(--font-heading)',
                fontWeight: 800,
                fontSize: '0.74rem',
                color: item.color === '#B8473F' ? '#FFFBF3' : '#1D110B',
                boxShadow: isSelected ? '0 0 0 2px #FFFBF3' : 'none',
              }}
            >
              {item.topic}
            </button>
          );
        })}
      </div>

      {/* Topic Chips Legend */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
        gap: '0.65rem',
      }}>
        {items.map((item) => (
          <button
            key={`legend-${item.id}`}
            type="button"
            onClick={() => onSelectClip && onSelectClip(item.id)}
            style={{
              textAlign: 'left',
              padding: '0.65rem 0.8rem',
              borderRadius: '10px',
              border: '2px solid var(--border)',
              background: selectedClipId === item.id ? 'var(--color-latte)' : 'var(--color-foam)',
              boxShadow: '2px 2px 0 var(--border)',
              cursor: 'pointer',
              color: 'var(--text)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem', marginBottom: '2px' }}>
              <span style={{
                display: 'inline-block',
                width: '10px',
                height: '10px',
                borderRadius: '50%',
                backgroundColor: item.color,
                border: '1.5px solid var(--border)',
                flexShrink: 0,
              }} />
              <span style={{ fontWeight: 800, fontSize: '0.84rem', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {item.topic}
              </span>
              <span style={{ fontSize: '0.72rem', fontWeight: 800, color: 'var(--color-caramel)' }}>
                {Math.round(item.score * 100)}%
              </span>
            </div>

            {item.subtopic && (
              <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '2px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {item.subtopic}
              </div>
            )}

            <div style={{ fontSize: '0.74rem', fontFamily: 'monospace', fontWeight: 700, color: 'var(--text-muted)' }}>
              {formatTs(item.start)} – {formatTs(item.end)} ({Math.round(item.end - item.start)}s)
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
