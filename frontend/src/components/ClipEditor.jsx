import React, { useState } from 'react';
import { Sliders, RefreshCw, Gauge, AlertCircle, CheckCircle2, Layers } from 'lucide-react';
import { SPEED_PRESETS } from './SpeedControl';
import { api } from '../services/api';

export default function ClipEditor({
  jobId,
  kind = 'video',
  topics = [],
  clips = [],
  pipelineConfig = {},
  onClipsUpdated,
}) {
  const [minClipSeconds, setMinClipSeconds] = useState(pipelineConfig.min_clip_seconds || 15);
  const [maxClipSeconds, setMaxClipSeconds] = useState(pipelineConfig.max_clip_seconds || 60);
  const [maxClips, setMaxClips] = useState(pipelineConfig.max_clips || 5);
  const [topicFilterInput, setTopicFilterInput] = useState('');
  const [selectedTopics, setSelectedTopics] = useState([]);

  // Per-platform speed map
  const platformKeys = clips && clips[0] ? Object.keys(clips[0].platforms || {}) : [];
  const [platformSpeeds, setPlatformSpeeds] = useState(() => {
    const initial = { ...(pipelineConfig.platform_speeds || {}) };
    if (clips && clips[0] && clips[0].platforms) {
      Object.entries(clips[0].platforms).forEach(([pid, pdata]) => {
        if (!initial[pid] && pdata?.media?.speed) {
          initial[pid] = pdata.media.speed;
        }
      });
    }
    return initial;
  });
  const [batchSpeed, setBatchSpeed] = useState(1.0);
  const [preservePitch, setPreservePitch] = useState(
    pipelineConfig.preserve_pitch !== undefined ? pipelineConfig.preserve_pitch : true
  );

  const [isRegenerating, setIsRegenerating] = useState(false);
  const [isApplyingBatch, setIsApplyingBatch] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const uniqueTopicNames = Array.from(
    new Set(
      [...(topics || []), ...(clips || [])]
        .map(t => t.topic)
        .filter(Boolean)
    )
  );

  const toggleTopicChip = (name) => {
    setSelectedTopics(prev =>
      prev.includes(name) ? prev.filter(t => t !== name) : [...prev, name]
    );
  };

  const handleRegenerate = async () => {
    setErrorMsg('');
    setStatusMsg('');
    setIsRegenerating(true);
    try {
      const customFilters = topicFilterInput
        .split(',')
        .map(s => s.trim())
        .filter(Boolean);
      const combinedFilter = Array.from(new Set([...selectedTopics, ...customFilters]));

      const res = await api.regenerateClips({
        job_id: jobId,
        min_clip_seconds: Number(minClipSeconds),
        max_clip_seconds: Number(maxClipSeconds),
        max_clips: Number(maxClips),
        topic_filter: combinedFilter,
        platform_speeds: platformSpeeds,
        preserve_pitch: preservePitch,
      });

      if (onClipsUpdated) {
        onClipsUpdated(res.clips || [], res.extras, res.warning);
      }
      setStatusMsg(`Regenerated ${(res.clips || []).length} context-aligned clip(s)!`);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to regenerate clips');
    } finally {
      setIsRegenerating(false);
    }
  };

  const handleApplyBatchSpeed = async () => {
    setErrorMsg('');
    setStatusMsg('');
    setIsApplyingBatch(true);
    try {
      const res = await api.applySpeed({
        job_id: jobId,
        clip_id: 'all_clips',
        speed: Number(batchSpeed),
        preserve_pitch: preservePitch,
      });
      if (onClipsUpdated && res.clips) {
        onClipsUpdated(res.clips);
      }
      setStatusMsg(`Applied ${batchSpeed}x speed across all ${(res.clips || []).length} clips!`);
    } catch (err) {
      setErrorMsg(err.message || 'Batch speed update failed');
    } finally {
      setIsApplyingBatch(false);
    }
  };

  return (
    <div className="brutal-card" style={{ padding: '1.5rem', marginBottom: '2.5rem' }}>
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.75rem',
        marginBottom: '1.25rem',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Sliders size={20} color="var(--color-caramel)" />
          <div>
            <h3 style={{ fontSize: '1.25rem', fontWeight: 800 }}>Clip & Platform Speed Studio</h3>
            <p style={{ fontSize: '0.84rem', color: 'var(--text-muted)' }}>
              Regenerate clips by topic or duration, or assign custom playback speeds per platform.
            </p>
          </div>
        </div>
      </div>

      {/* Topic & Duration Controls */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
        gap: '1rem',
        marginBottom: '1.25rem',
      }}>
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem', marginBottom: '0.3rem' }}>
            <label style={{ fontWeight: 700 }}>Min Clip Seconds:</label>
            <span style={{ fontWeight: 800, color: 'var(--color-caramel)' }}>{minClipSeconds}s</span>
          </div>
          <input
            type="range"
            min="5"
            max="90"
            step="5"
            value={minClipSeconds}
            onChange={(e) => {
              const v = Number(e.target.value);
              setMinClipSeconds(v);
              if (v >= maxClipSeconds) setMaxClipSeconds(Math.min(180, v + 15));
            }}
            style={{ width: '100%', accentColor: 'var(--color-caramel)' }}
          />
        </div>

        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem', marginBottom: '0.3rem' }}>
            <label style={{ fontWeight: 700 }}>Max Clip Seconds:</label>
            <span style={{ fontWeight: 800, color: 'var(--color-caramel)' }}>{maxClipSeconds}s</span>
          </div>
          <input
            type="range"
            min="15"
            max="180"
            step="5"
            value={maxClipSeconds}
            onChange={(e) => {
              const v = Number(e.target.value);
              setMaxClipSeconds(v);
              if (v <= minClipSeconds) setMinClipSeconds(Math.max(5, v - 10));
            }}
            style={{ width: '100%', accentColor: 'var(--color-caramel)' }}
          />
        </div>

        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem', marginBottom: '0.3rem' }}>
            <label style={{ fontWeight: 700 }}>Max Clips:</label>
            <span style={{ fontWeight: 800, color: 'var(--color-caramel)' }}>{maxClips} clips</span>
          </div>
          <input
            type="range"
            min="1"
            max="15"
            value={maxClips}
            onChange={(e) => setMaxClips(Number(e.target.value))}
            style={{ width: '100%', accentColor: 'var(--color-caramel)' }}
          />
        </div>
      </div>

      {/* Topic Filter */}
      <div style={{ marginBottom: '1.25rem' }}>
        <label style={{ display: 'block', fontSize: '0.85rem', fontWeight: 700, marginBottom: '0.45rem' }}>
          Filter by Topic (optional — leave empty to include all topics):
        </label>

        {uniqueTopicNames.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.6rem' }}>
            {uniqueTopicNames.map((tName) => {
              const active = selectedTopics.includes(tName);
              return (
                <button
                  key={tName}
                  type="button"
                  onClick={() => toggleTopicChip(tName)}
                  className={`brutal-btn ${active ? '' : 'brutal-btn-secondary'}`}
                  style={{
                    padding: '0.28rem 0.65rem',
                    fontSize: '0.76rem',
                    borderWidth: '2px',
                    boxShadow: active ? '2px 2px 0 var(--border)' : '1px 1px 0 var(--border)',
                  }}
                >
                  {tName}
                </button>
              );
            })}
          </div>
        )}

        <input
          type="text"
          className="brutal-input"
          placeholder="Or type comma-separated keywords/topics (e.g. Data Types, Functions)"
          value={topicFilterInput}
          onChange={(e) => setTopicFilterInput(e.target.value)}
          style={{ padding: '0.5rem 0.85rem', fontSize: '0.88rem' }}
        />
      </div>

      {/* Platform-Specific Export Speeds (Video/Audio only) */}
      {(kind === 'video' || kind === 'audio') && platformKeys.length > 0 && (
        <div style={{
          padding: '1rem',
          borderRadius: '12px',
          border: '2px solid var(--border)',
          background: 'var(--color-foam)',
          marginBottom: '1.25rem',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', marginBottom: '0.65rem' }}>
            <Gauge size={16} color="var(--color-caramel)" />
            <span style={{ fontWeight: 800, fontSize: '0.9rem' }}>
              Platform-Specific Speeds (applied on Regenerate)
            </span>
          </div>

          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))',
            gap: '0.65rem',
          }}>
            {platformKeys.map((pid) => {
              const pInfo = clips[0].platforms[pid];
              const val = platformSpeeds[pid] ?? 1.0;
              return (
                <div key={pid} style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                  <label style={{ fontSize: '0.78rem', fontWeight: 700 }}>
                    {pInfo?.emoji} {pInfo?.label || pid}
                  </label>
                  <select
                    className="brutal-input"
                    value={val}
                    onChange={(e) => setPlatformSpeeds(prev => ({ ...prev, [pid]: parseFloat(e.target.value) }))}
                    style={{ padding: '0.35rem 0.6rem', fontSize: '0.82rem' }}
                  >
                    {SPEED_PRESETS.map(p => (
                      <option key={p.speed} value={p.speed}>
                        {p.label} ({p.mode})
                      </option>
                    ))}
                  </select>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Action Row */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.85rem',
      }}>
        <button
          type="button"
          onClick={handleRegenerate}
          disabled={isRegenerating || isApplyingBatch}
          className="brutal-btn"
          style={{ padding: '0.55rem 1.2rem', fontSize: '0.9rem' }}
        >
          <RefreshCw size={15} />
          <span>{isRegenerating ? 'Regenerating Clips...' : 'Regenerate Clips'}</span>
        </button>

        {(kind === 'video' || kind === 'audio') && clips.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
              <Layers size={14} color="var(--color-caramel)" /> All Clips Speed:
            </span>
            <select
              className="brutal-input"
              value={batchSpeed}
              onChange={(e) => setBatchSpeed(parseFloat(e.target.value))}
              style={{ width: 'auto', padding: '0.38rem 0.6rem', fontSize: '0.82rem' }}
            >
              {SPEED_PRESETS.map(p => (
                <option key={p.speed} value={p.speed}>{p.label} — {p.mode}</option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleApplyBatchSpeed}
              disabled={isApplyingBatch || isRegenerating}
              className="brutal-btn brutal-btn-secondary"
              style={{ padding: '0.45rem 0.9rem', fontSize: '0.82rem' }}
            >
              {isApplyingBatch ? 'Applying...' : 'Apply to All Clips'}
            </button>
          </div>
        )}
      </div>

      {statusMsg && (
        <div style={{
          marginTop: '0.9rem',
          padding: '0.6rem 0.85rem',
          borderRadius: '10px',
          border: '2px solid var(--border)',
          background: 'rgba(159, 184, 138, 0.25)',
          fontSize: '0.84rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '0.45rem',
        }}>
          <CheckCircle2 size={16} color="var(--color-matcha)" />
          <span>{statusMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div style={{
          marginTop: '0.9rem',
          padding: '0.6rem 0.85rem',
          borderRadius: '10px',
          border: '2px solid var(--border)',
          background: 'var(--color-blush)',
          color: '#1D110B',
          fontSize: '0.84rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '0.45rem',
        }}>
          <AlertCircle size={16} color="#B8473F" />
          <span>{errorMsg}</span>
        </div>
      )}
    </div>
  );
}
