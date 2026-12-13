import React, { useEffect, useState } from 'react';
import { Flame, Clock, ChevronLeft, ChevronRight, Sparkles, RefreshCw } from 'lucide-react';
import ResultCard from './ResultCard';
import CopyButton from './CopyButton';
import SpeedControl from './SpeedControl';
import SpeedPreview from './SpeedPreview';
import { api, resolveApiUrl } from '../services/api';

export default function ClipCard({
  clip,
  jobId,
  kind = 'video',
  highlighted = false,
  onUpdateContent,
  onSpeedApplied,
  onRegenerateTopic,
}) {
  const {
    id,
    topic,
    subtopic,
    title,
    hook,
    importance,
    score,
    reason,
    start,
    end,
    duration,
    original_duration,
    keywords,
    key_points,
    platforms,
    carousel,
    thumbnail,
    srt,
  } = clip;

  const platformKeys = Object.keys(platforms || {});
  const [activeTab, setActiveTab] = useState(platformKeys[0] || 'carousel');
  const [currentSlide, setCurrentSlide] = useState(0);

  const activePlatformData = platforms ? platforms[activeTab] : null;
  const activeMedia = activePlatformData ? activePlatformData.media : null;

  const baseOrigDur = Number(original_duration || activeMedia?.original_duration || (end - start) || duration || 0);
  const currentRenderedSpeed = Number(activeMedia?.speed || clip.speed || 1.0);
  const currentAdjustedDur = Number(activeMedia?.adjusted_duration || activeMedia?.duration || clip.adjusted_duration || duration || 0);

  const [selectedSpeed, setSelectedSpeed] = useState(currentRenderedSpeed);
  const [preservePitch, setPreservePitch] = useState(
    activeMedia?.preserve_pitch !== undefined ? activeMedia.preserve_pitch : true
  );
  const [applyScope, setApplyScope] = useState('platform'); // 'platform' | 'all'
  const [isApplyingSpeed, setIsApplyingSpeed] = useState(false);
  const [speedMsg, setSpeedMsg] = useState('');
  const [speedErr, setSpeedErr] = useState('');
  const [isRegeneratingOne, setIsRegeneratingOne] = useState(false);

  useEffect(() => {
    setSelectedSpeed(currentRenderedSpeed);
    setSpeedMsg('');
    setSpeedErr('');
  }, [activeTab, currentRenderedSpeed]);

  const scorePercentage = Math.round((score || importance || 0.8) * 100);

  const aspect = activePlatformData?.aspect || '9:16';
  let aspectRatioClass = '9/16';
  let maxWidth = '260px';
  if (aspect === '16:9') {
    aspectRatioClass = '16/9';
    maxWidth = '380px';
  } else if (aspect === '1:1') {
    aspectRatioClass = '1/1';
    maxWidth = '300px';
  } else if (aspect === '4:5') {
    aspectRatioClass = '4/5';
    maxWidth = '270px';
  }

  const handleApplySpeed = async (spd, pitch) => {
    setIsApplyingSpeed(true);
    setSpeedMsg('');
    setSpeedErr('');
    try {
      const targetPlatform = applyScope === 'platform' && activeTab !== 'carousel' ? activeTab : 'all';
      const res = await api.applySpeed({
        job_id: jobId,
        clip_id: id,
        platform: targetPlatform,
        speed: spd,
        preserve_pitch: pitch,
      });

      if (onSpeedApplied && res.clips && res.clips[0]) {
        onSpeedApplied(res.clips[0]);
      }

      const scopeLabel = targetPlatform === 'all'
        ? 'all platforms of this clip'
        : (activePlatformData?.label || targetPlatform);
      setSpeedMsg(
        `Applied ${res.speed}x to ${scopeLabel} — verified duration: ${Number(res.adjusted_duration).toFixed(2)}s`
      );
    } catch (err) {
      setSpeedErr(err.message || 'Speed processing failed');
    } finally {
      setIsApplyingSpeed(false);
    }
  };

  const handleResetSpeed = async () => {
    if (Math.abs(currentRenderedSpeed - 1.0) >= 0.01) {
      await handleApplySpeed(1.0, preservePitch);
    }
  };

  const handleRegenerateThisTopic = async () => {
    if (!onRegenerateTopic) return;
    setIsRegeneratingOne(true);
    try {
      await onRegenerateTopic(topic);
    } finally {
      setIsRegeneratingOne(false);
    }
  };

  return (
    <div
      id={id}
      className="brutal-card"
      style={{
        padding: '1.5rem',
        marginBottom: '2.5rem',
        boxShadow: highlighted ? '0 0 0 4px var(--color-caramel), var(--shadow-offset)' : undefined,
      }}
    >
      {/* Top Bar: Topic, Subtopic, Timestamps, Score */}
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'flex-start',
        flexWrap: 'wrap',
        gap: '0.75rem',
        marginBottom: '1rem',
        paddingBottom: '1rem',
        borderBottom: '2.5px solid var(--border)'
      }}>
        <div style={{ flex: '1 1 320px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.3rem', flexWrap: 'wrap' }}>
            <span className="brutal-badge" style={{ backgroundColor: 'var(--color-latte)' }}>
              {id.toUpperCase()}
            </span>
            <span className="brutal-badge" style={{ backgroundColor: 'var(--color-foam)', textTransform: 'none' }}>
              {topic}
            </span>
            {subtopic && (
              <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)', fontWeight: 700 }}>
                • {subtopic}
              </span>
            )}
          </div>
          <h3 style={{ fontSize: '1.35rem', fontWeight: 800 }}>{title}</h3>
          {hook && (
            <p className="handwritten" style={{ color: 'var(--color-caramel)', marginTop: '0.2rem' }}>
              &ldquo;{hook}&rdquo;
            </p>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.55rem', flexWrap: 'wrap' }}>
          <span className="brutal-badge brutal-badge-time" style={{ textTransform: 'none' }}>
            <Clock size={13} /> {start.toFixed(1)}s – {end.toFixed(1)}s (Orig: {baseOrigDur.toFixed(1)}s)
          </span>

          {currentRenderedSpeed !== 1.0 && (
            <span className="brutal-badge" style={{ backgroundColor: 'var(--color-caramel)', color: '#FFFBF3', textTransform: 'none' }}>
              {currentRenderedSpeed}x → {currentAdjustedDur.toFixed(1)}s
            </span>
          )}

          <span
            className="brutal-badge brutal-badge-berry"
            style={{ fontSize: '0.85rem', padding: '0.3rem 0.75rem' }}
          >
            <Flame size={14} fill="#FFFBF3" /> {scorePercentage}% SCORE
          </span>

          {onRegenerateTopic && (
            <button
              type="button"
              onClick={handleRegenerateThisTopic}
              disabled={isRegeneratingOne}
              className="brutal-btn brutal-btn-secondary"
              style={{ padding: '0.3rem 0.7rem', fontSize: '0.76rem', borderWidth: '2px' }}
              title="Regenerate clips focused on this topic"
            >
              <RefreshCw size={12} />
              <span>{isRegeneratingOne ? 'Working...' : 'Focus Topic'}</span>
            </button>
          )}
        </div>
      </div>

      {/* AI Explanation & Key Points */}
      {(reason || (key_points && key_points.length > 0)) && (
        <div style={{
          padding: '0.75rem 1rem',
          borderRadius: '12px',
          border: '2px solid var(--border)',
          background: 'var(--color-foam)',
          marginBottom: '1rem',
          fontSize: '0.85rem',
        }}>
          {reason && (
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.45rem', marginBottom: key_points?.length ? '0.45rem' : 0 }}>
              <Sparkles size={15} color="var(--color-caramel)" style={{ marginTop: '2px', flexShrink: 0 }} />
              <span><strong>Selection Reason:</strong> {reason}</span>
            </div>
          )}
          {key_points && key_points.length > 0 && (
            <div style={{ color: 'var(--text-muted)', paddingLeft: '1.25rem' }}>
              {key_points.slice(0, 3).map((pt, idx) => (
                <div key={idx}>• {pt}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Keywords Chips */}
      {keywords && keywords.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '1.25rem' }}>
          {keywords.map((kw, idx) => (
            <span
              key={idx}
              className="brutal-badge brutal-badge-chip"
              style={{ fontSize: '0.78rem', textTransform: 'none' }}
            >
              #{kw}
            </span>
          ))}
        </div>
      )}

      {/* Platform Tabs */}
      <div style={{
        display: 'flex',
        gap: '0.5rem',
        flexWrap: 'wrap',
        marginBottom: '1.5rem',
        borderBottom: '2px solid var(--border)',
        paddingBottom: '0.75rem'
      }}>
        {platformKeys.map(pid => {
          const p = platforms[pid];
          const isSelected = activeTab === pid;
          const pSpeed = p?.media?.speed;
          return (
            <button
              key={pid}
              onClick={() => setActiveTab(pid)}
              className={`brutal-btn ${isSelected ? '' : 'brutal-btn-secondary'}`}
              style={{
                padding: '0.4rem 0.85rem',
                fontSize: '0.85rem',
                boxShadow: isSelected ? '3px 3px 0 var(--border)' : '1px 1px 0 var(--border)'
              }}
            >
              <span>{p.emoji}</span>
              <span>{p.label.split(' ')[0]}</span>
              {pSpeed && Math.abs(pSpeed - 1.0) >= 0.01 && (
                <span style={{ fontSize: '0.72rem', opacity: 0.9 }}>({pSpeed}x)</span>
              )}
            </button>
          );
        })}

        {carousel && carousel.length > 0 && (
          <button
            onClick={() => setActiveTab('carousel')}
            className={`brutal-btn ${activeTab === 'carousel' ? '' : 'brutal-btn-secondary'}`}
            style={{
              padding: '0.4rem 0.85rem',
              fontSize: '0.85rem',
              boxShadow: activeTab === 'carousel' ? '3px 3px 0 var(--border)' : '1px 1px 0 var(--border)'
            }}
          >
            <span>📑</span>
            <span>Carousel Cards ({carousel.length})</span>
          </button>
        )}
      </div>

      {/* Tab Content: Platform Media, Speed Control & ResultCard */}
      {activeTab !== 'carousel' && activePlatformData && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div style={{
            display: 'grid',
            gridTemplateColumns: activeMedia?.url ? 'minmax(250px, auto) 1fr' : '1fr',
            gap: '1.5rem',
            alignItems: 'start'
          }}>
            {/* Live Speed Preview Player */}
            {activeMedia && activeMedia.url && (
              <SpeedPreview
                src={resolveApiUrl(activeMedia.url)}
                poster={thumbnail ? resolveApiUrl(thumbnail) : undefined}
                kind="video"
                speed={selectedSpeed}
                renderedSpeed={currentRenderedSpeed}
                preservePitch={preservePitch}
                originalDuration={baseOrigDur}
                aspectRatio={aspectRatioClass}
                maxWidth={maxWidth}
                width={activeMedia.width}
                height={activeMedia.height}
                trimmed={activeMedia.trimmed}
              />
            )}

            {/* Composed Copy and Formatter */}
            <ResultCard
              jobId={jobId}
              clipId={id}
              platformId={activeTab}
              platformData={activePlatformData}
              srtUrl={srt}
              onUpdate={onUpdateContent}
            />
          </div>

          {/* Per-Clip / Per-Platform Speed Control */}
          {(kind === 'video' || kind === 'audio') && activeMedia && (
            <div>
              <div style={{
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem',
                marginBottom: '0.5rem',
                flexWrap: 'wrap',
              }}>
                <span style={{ fontSize: '0.82rem', fontWeight: 800 }}>Apply Target:</span>
                <button
                  type="button"
                  onClick={() => setApplyScope('platform')}
                  className={`brutal-btn ${applyScope === 'platform' ? '' : 'brutal-btn-secondary'}`}
                  style={{ padding: '0.25rem 0.65rem', fontSize: '0.76rem', borderWidth: '2px' }}
                >
                  Only {activePlatformData.label}
                </button>
                <button
                  type="button"
                  onClick={() => setApplyScope('all')}
                  className={`brutal-btn ${applyScope === 'all' ? '' : 'brutal-btn-secondary'}`}
                  style={{ padding: '0.25rem 0.65rem', fontSize: '0.76rem', borderWidth: '2px' }}
                >
                  All Platforms of {id.toUpperCase()}
                </button>
              </div>

              <SpeedControl
                title={`Clip Speed Control (${applyScope === 'platform' ? activePlatformData.label : 'All Platforms'})`}
                speed={selectedSpeed}
                onSpeedChange={setSelectedSpeed}
                preservePitch={preservePitch}
                onPreservePitchChange={setPreservePitch}
                originalDuration={baseOrigDur}
                appliedSpeed={currentRenderedSpeed}
                appliedDuration={currentAdjustedDur}
                onApplySpeed={handleApplySpeed}
                onResetSpeed={handleResetSpeed}
                isApplying={isApplyingSpeed}
                applyLabel={applyScope === 'platform' ? `Apply Speed to ${activePlatformData.label.split(' ')[0]}` : 'Apply Speed to Clip'}
                statusMessage={speedMsg}
                errorMessage={speedErr}
              />
            </div>
          )}
        </div>
      )}

      {/* Tab Content: Carousel Cards */}
      {activeTab === 'carousel' && carousel && (
        <div style={{
          background: 'var(--card-bg)',
          border: '2.5px solid var(--border)',
          borderRadius: '14px',
          padding: '1.5rem',
          boxShadow: '4px 4px 0 var(--border)'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <span style={{ fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: '1rem' }}>
              Slide {currentSlide + 1} of {carousel.length}
            </span>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <CopyButton text={carousel.join('\n\n---\n\n')} label="Copy All Slides" />
            </div>
          </div>

          <div style={{
            background: 'var(--color-latte)',
            border: '2px solid var(--border)',
            borderRadius: '12px',
            padding: '2rem',
            minHeight: '200px',
            boxShadow: '3px 3px 0 var(--border)',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            marginBottom: '1.25rem'
          }}>
            <div style={{
              whiteSpace: 'pre-wrap',
              fontSize: '1.05rem',
              fontWeight: 700,
              fontFamily: 'var(--font-heading)',
              color: 'var(--color-espresso)',
              lineHeight: 1.4
            }}>
              {carousel[currentSlide]}
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <button
              onClick={() => setCurrentSlide(prev => Math.max(0, prev - 1))}
              disabled={currentSlide === 0}
              className="brutal-btn brutal-btn-secondary"
              style={{ padding: '0.45rem 0.9rem', fontSize: '0.85rem' }}
            >
              <ChevronLeft size={16} />
              <span>Previous</span>
            </button>

            <div style={{ display: 'flex', gap: '6px' }}>
              {carousel.map((_, idx) => (
                <span
                  key={idx}
                  onClick={() => setCurrentSlide(idx)}
                  style={{
                    width: '12px',
                    height: '12px',
                    borderRadius: '50%',
                    border: '1.5px solid var(--border)',
                    backgroundColor: currentSlide === idx ? 'var(--color-caramel)' : 'var(--color-cream)',
                    cursor: 'pointer',
                    display: 'inline-block'
                  }}
                />
              ))}
            </div>

            <button
              onClick={() => setCurrentSlide(prev => Math.min(carousel.length - 1, prev + 1))}
              disabled={currentSlide === carousel.length - 1}
              className="brutal-btn"
              style={{ padding: '0.45rem 0.9rem', fontSize: '0.85rem' }}
            >
              <span>Next</span>
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
