import React, { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Download,
  Clock,
  Layers,
  Film,
  Share2,
  ChevronDown,
  ChevronUp,
  ArrowLeft,
  Gauge,
} from 'lucide-react';
import ProcessingStatus from '../components/ProcessingStatus';
import ClipCard from '../components/ClipCard';
import ExtrasPanel from '../components/ExtrasPanel';
import CopyButton from '../components/CopyButton';
import AIStatus from '../components/AIStatus';
import TopicTimeline from '../components/TopicTimeline';
import ClipEditor from '../components/ClipEditor';
import SpeedControl from '../components/SpeedControl';
import SpeedPreview from '../components/SpeedPreview';
import { api, resolveApiUrl } from '../services/api';

export default function Results() {
  const { jobId } = useParams();

  const [statusData, setStatusData] = useState(null);
  const [jobResult, setJobResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showTranscript, setShowTranscript] = useState(false);
  const [selectedClipId, setSelectedClipId] = useState(null);

  // Original full-video speed control state
  const [showOriginalSpeed, setShowOriginalSpeed] = useState(false);
  const [origSpeed, setOrigSpeed] = useState(1.0);
  const [origPreservePitch, setOrigPreservePitch] = useState(true);
  const [origApplying, setOrigApplying] = useState(false);
  const [origSpeedOutput, setOrigSpeedOutput] = useState(null);
  const [origSpeedMsg, setOrigSpeedMsg] = useState('');
  const [origSpeedErr, setOrigSpeedErr] = useState('');

  useEffect(() => {
    let intervalId = null;
    let isMounted = true;
    let consecutiveErrors = 0;

    async function checkStatus() {
      try {
        const s = await api.getStatus(jobId);
        if (!isMounted) return;
        consecutiveErrors = 0;
        setStatusData(s);

        if (s.status === 'completed') {
          clearInterval(intervalId);
          const fullJob = await api.getResults(jobId);
          if (isMounted) {
            setJobResult(fullJob);
            if (fullJob?.speed_settings?.original) {
              setOrigSpeedOutput(fullJob.speed_settings.original);
              setOrigSpeed(fullJob.speed_settings.original.speed || 1.0);
            }
            setLoading(false);
          }
        } else if (s.status === 'failed') {
          clearInterval(intervalId);
          setLoading(false);
        }
      } catch (err) {
        if (!isMounted) return;
        const msg = (err?.message || '').toLowerCase();
        if (msg.includes('not found')) {
          setError('Job not found or expired (free cloud instances reset temporary files on restart). Please upload again.');
          setLoading(false);
          clearInterval(intervalId);
          return;
        }
        consecutiveErrors += 1;
        if (consecutiveErrors >= 24) {
          setError(err.message || 'Unable to reach backend server.');
          setLoading(false);
          clearInterval(intervalId);
        }
      }
    }

    checkStatus();
    intervalId = setInterval(checkStatus, 2500);

    return () => {
      isMounted = false;
      if (intervalId) clearInterval(intervalId);
    };
  }, [jobId]);

  const handleUpdateClipContent = (clipId, platformId, newContent) => {
    if (!jobResult) return;
    const updatedClips = jobResult.clips.map(c => {
      if (c.id === clipId && c.platforms && c.platforms[platformId]) {
        return {
          ...c,
          platforms: {
            ...c.platforms,
            [platformId]: {
              ...c.platforms[platformId],
              content: newContent
            }
          }
        };
      }
      return c;
    });
    setJobResult({ ...jobResult, clips: updatedClips });
  };

  const handleClipSpeedApplied = (updatedClip) => {
    if (!jobResult || !updatedClip) return;
    const updatedClips = (jobResult.clips || []).map(c =>
      c.id === updatedClip.id ? updatedClip : c
    );
    setJobResult({ ...jobResult, clips: updatedClips });
  };

  const handleClipsUpdated = (newClips, newExtras, newWarning) => {
    if (!jobResult) return;
    setJobResult(prev => ({
      ...prev,
      clips: newClips || prev.clips,
      extras: newExtras !== undefined ? newExtras : prev.extras,
      warning: newWarning !== undefined ? newWarning : prev.warning,
    }));
  };

  const handleAnalysisRetried = (res) => {
    if (!jobResult || !res) return;
    setJobResult(prev => ({
      ...prev,
      ai_provider: res.ai_provider || prev.ai_provider,
      ai_model: res.ai_model || prev.ai_model,
      ai_status: res.ai_status || prev.ai_status,
      warning: res.warning,
      summary: res.summary || prev.summary,
      keywords: res.keywords || prev.keywords,
      clips: res.clips || prev.clips,
      extras: res.extras || prev.extras,
    }));
  };

  const handleSelectClipFromTimeline = (clipId) => {
    setSelectedClipId(clipId);
    const el = document.getElementById(clipId);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const handleApplyOriginalSpeed = async (spd, pitch) => {
    setOrigApplying(true);
    setOrigSpeedMsg('');
    setOrigSpeedErr('');
    try {
      const res = await api.applySpeed({
        job_id: jobId,
        clip_id: 'original',
        speed: spd,
        preserve_pitch: pitch,
      });
      setOrigSpeedOutput(res);
      setOrigSpeedMsg(
        `Original ${jobResult?.kind || 'media'} rendered at ${res.speed}x (${Number(res.adjusted_duration).toFixed(2)}s verified via ffprobe).`
      );
    } catch (err) {
      setOrigSpeedErr(err.message || 'Failed to apply speed to original video');
    } finally {
      setOrigApplying(false);
    }
  };

  const handleFocusTopicRegenerate = async (topicName) => {
    const res = await api.regenerateClips({
      job_id: jobId,
      min_clip_seconds: jobResult?.pipeline_config?.min_clip_seconds || 15,
      max_clip_seconds: jobResult?.pipeline_config?.max_clip_seconds || 60,
      max_clips: jobResult?.pipeline_config?.max_clips || 5,
      topic_filter: [topicName],
    });
    handleClipsUpdated(res.clips, res.extras, res.warning);
  };

  if (error) {
    return (
      <div style={{ maxWidth: '800px', margin: '3rem auto', padding: '0 1.5rem' }}>
        <div className="brutal-card" style={{ padding: '2rem', background: 'var(--color-blush)', color: '#1D110B' }}>
          <h2 style={{ fontSize: '1.5rem', marginBottom: '0.5rem', color: '#B8473F' }}>Unable to load results</h2>
          <p style={{ marginBottom: '1.5rem', color: '#1D110B', fontWeight: 600 }}>{error}</p>
          <Link to="/" className="brutal-btn">Return to Upload</Link>
        </div>
      </div>
    );
  }

  if (!jobResult || statusData?.status === 'processing' || statusData?.status === 'pending') {
    return (
      <div style={{ maxWidth: '900px', margin: '2rem auto', padding: '0 1.5rem' }}>
        <ProcessingStatus
          statusData={statusData || { stage: 'init', progress: 5, message: 'Connecting...', status: 'processing' }}
          onRetry={() => window.location.reload()}
        />
      </div>
    );
  }

  const {
    filename,
    kind,
    summary,
    warning,
    keywords,
    metadata,
    clips,
    extras,
    transcript,
    scenes,
    topics,
    ai_provider,
    ai_model,
    ai_status,
    pipeline_config,
  } = jobResult;
  const durationSec = metadata?.original_duration || metadata?.duration || 0;
  const platformCount = clips && clips[0] ? Object.keys(clips[0].platforms || {}).length : 0;
  const isMedia = kind === 'video' || kind === 'audio';
  const originalSourceUrl = resolveApiUrl(`/api/download/${jobId}/${encodeURIComponent(filename)}`);

  return (
    <div style={{ maxWidth: '1100px', margin: '0 auto', padding: '2rem 1.5rem 5rem' }}>
      {/* Navigation & Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
        <Link to="/" className="brutal-btn brutal-btn-secondary" style={{ padding: '0.45rem 0.85rem', fontSize: '0.85rem' }}>
          <ArrowLeft size={16} />
          <span>New Repurpose</span>
        </Link>

        <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
          {isMedia && (
            <button
              type="button"
              onClick={() => setShowOriginalSpeed(prev => !prev)}
              className="brutal-btn brutal-btn-secondary"
              style={{ padding: '0.55rem 1rem', fontSize: '0.85rem' }}
            >
              <Gauge size={16} />
              <span>{showOriginalSpeed ? 'Hide Full Video Speed' : 'Full Video Speed Control'}</span>
            </button>
          )}

          <a
            href={api.getDownloadAllUrl(jobId)}
            download={`repurposed_${jobId}.zip`}
            className="brutal-btn brutal-btn-matcha"
            style={{ textDecoration: 'none', padding: '0.65rem 1.4rem' }}
          >
            <Download size={18} />
            <span>Download Everything (.ZIP)</span>
          </a>
        </div>
      </div>

      {/* Main Title & Summary */}
      <div className="brutal-card" style={{ padding: '1.75rem', marginBottom: '2rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', marginBottom: '0.5rem', flexWrap: 'wrap' }}>
          <span className="brutal-badge" style={{ backgroundColor: 'var(--color-caramel)', color: '#FFFBF3' }}>
            Ready for Publishing
          </span>
          <span className="brutal-badge" style={{ backgroundColor: 'var(--color-foam)' }}>
            JOB ID: {jobId}
          </span>
        </div>

        <h1 style={{ fontSize: 'clamp(1.6rem, 3.5vw, 2.4rem)', marginBottom: '0.65rem', wordBreak: 'break-all' }}>
          {filename}
        </h1>

        <p style={{ fontSize: '1.05rem', color: 'var(--text-muted)', lineHeight: 1.5, marginBottom: '1.25rem' }}>
          {summary || 'Content synthesized and repurposed into tailored multi-channel assets.'}
        </p>

        {keywords && keywords.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
            {keywords.map((kw, i) => (
              <span key={i} className="brutal-badge" style={{ backgroundColor: 'var(--color-latte)', textTransform: 'none' }}>
                #{kw}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* AI Status & Retry Panel */}
      <AIStatus
        jobId={jobId}
        jobProvider={ai_provider}
        jobModel={ai_model}
        jobAiStatus={ai_status}
        warning={warning}
        onAnalysisRetried={handleAnalysisRetried}
      />

      {/* Full Original Video/Audio Speed Panel (toggleable) */}
      {isMedia && showOriginalSpeed && (
        <div className="brutal-card" style={{ padding: '1.5rem', marginBottom: '2rem' }}>
          <h3 style={{ fontSize: '1.25rem', fontWeight: 800, marginBottom: '1rem' }}>
            Complete Original {kind === 'audio' ? 'Audio' : 'Video'} Speed Control
          </h3>
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: '1.25rem',
            alignItems: 'start',
          }}>
            <div>
              <SpeedPreview
                src={resolveApiUrl(origSpeedOutput?.url) || originalSourceUrl}
                kind={kind}
                speed={origSpeed}
                renderedSpeed={origSpeedOutput?.speed || 1.0}
                preservePitch={origPreservePitch}
                originalDuration={durationSec}
                aspectRatio="16/9"
                maxWidth="100%"
              />
              {origSpeedOutput?.download && (
                <div style={{ marginTop: '0.65rem', textAlign: 'center' }}>
                  <a
                    href={resolveApiUrl(origSpeedOutput.download)}
                    download
                    className="brutal-btn brutal-btn-matcha"
                    style={{ padding: '0.45rem 0.95rem', fontSize: '0.84rem', textDecoration: 'none' }}
                  >
                    <Download size={14} />
                    <span>Download Full {kind} ({origSpeedOutput.speed}x)</span>
                  </a>
                </div>
              )}
            </div>

            <SpeedControl
              title={`Full ${filename} Speed`}
              speed={origSpeed}
              onSpeedChange={setOrigSpeed}
              preservePitch={origPreservePitch}
              onPreservePitchChange={setOrigPreservePitch}
              originalDuration={durationSec}
              appliedSpeed={origSpeedOutput?.speed || 1.0}
              appliedDuration={origSpeedOutput?.adjusted_duration || null}
              onApplySpeed={handleApplyOriginalSpeed}
              onResetSpeed={() => handleApplyOriginalSpeed(1.0, origPreservePitch)}
              isApplying={origApplying}
              applyLabel="Render Full File at Speed"
              statusMessage={origSpeedMsg}
              errorMessage={origSpeedErr}
            />
          </div>
        </div>
      )}

      {/* Stat Cards */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
        gap: '1rem',
        marginBottom: '2.5rem'
      }}>
        <div className="brutal-card" style={{ padding: '1.25rem', textAlign: 'center' }}>
          <Clock size={20} color="var(--color-caramel)" style={{ margin: '0 auto 0.25rem' }} />
          <div style={{ fontSize: '1.6rem', fontWeight: 800 }}>
            {durationSec > 0 ? `${Math.floor(durationSec / 60)}m ${Math.floor(durationSec % 60)}s` : 'N/A'}
          </div>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
            Source Duration
          </span>
        </div>

        <div className="brutal-card" style={{ padding: '1.25rem', textAlign: 'center' }}>
          <Film size={20} color="var(--color-caramel)" style={{ margin: '0 auto 0.25rem' }} />
          <div style={{ fontSize: '1.6rem', fontWeight: 800 }}>
            {clips ? clips.length : 0}
          </div>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
            Cut Topic Clips
          </span>
        </div>

        <div className="brutal-card" style={{ padding: '1.25rem', textAlign: 'center' }}>
          <Share2 size={20} color="var(--color-caramel)" style={{ margin: '0 auto 0.25rem' }} />
          <div style={{ fontSize: '1.6rem', fontWeight: 800 }}>
            {platformCount}
          </div>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
            Platforms Formatted
          </span>
        </div>

        <div className="brutal-card" style={{ padding: '1.25rem', textAlign: 'center' }}>
          <Layers size={20} color="var(--color-caramel)" style={{ margin: '0 auto 0.25rem' }} />
          <div style={{ fontSize: '1.6rem', fontWeight: 800 }}>
            {transcript ? transcript.length : 0}
          </div>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
            Speech Segments
          </span>
        </div>
      </div>

      {/* Topic Timeline */}
      <TopicTimeline
        clips={clips}
        topics={topics}
        scenes={scenes}
        totalDuration={durationSec}
        selectedClipId={selectedClipId}
        onSelectClip={handleSelectClipFromTimeline}
      />

      {/* Clip Editor & Platform Speed Studio */}
      {transcript && transcript.length > 0 && (
        <ClipEditor
          jobId={jobId}
          kind={kind}
          topics={topics}
          clips={clips}
          pipelineConfig={pipeline_config}
          onClipsUpdated={handleClipsUpdated}
        />
      )}

      {/* Highlight Clips */}
      <section style={{ marginBottom: '3.5rem' }}>
        <h2 style={{ fontSize: '1.75rem', marginBottom: '1.25rem' }}>
          Context-Cut Highlight Clips
        </h2>
        {clips && clips.length > 0 ? (
          clips.map((clip) => (
            <ClipCard
              key={clip.id}
              clip={clip}
              jobId={jobId}
              kind={kind}
              highlighted={selectedClipId === clip.id}
              onUpdateContent={handleUpdateClipContent}
              onSpeedApplied={handleClipSpeedApplied}
              onRegenerateTopic={transcript && transcript.length > 0 ? handleFocusTopicRegenerate : null}
            />
          ))
        ) : (
          <div className="brutal-card" style={{ padding: '1.5rem', textAlign: 'center' }}>
            <p style={{ color: 'var(--text-muted)' }}>
              {transcript && transcript.length === 0 && isMedia
                ? 'No spoken speech was detected in this media, so no speech-based topic clips were cut. You can still use Full Video Speed Control above.'
                : 'No clips generated. Try adjusting duration or topic filters in the Clip Studio above.'}
            </p>
          </div>
        )}
      </section>

      {/* Extras Panel */}
      {extras && (
        <section style={{ marginBottom: '3.5rem' }}>
          <ExtrasPanel extras={extras} />
        </section>
      )}

      {/* Collapsible Full Transcript Section */}
      {transcript && transcript.length > 0 && (
        <section className="brutal-card" style={{ padding: '1.5rem' }}>
          <div
            onClick={() => setShowTranscript(!showTranscript)}
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              cursor: 'pointer'
            }}
          >
            <div>
              <h3 style={{ fontSize: '1.25rem', fontWeight: 800 }}>
                Full Timestamped Transcript ({transcript.length} segments)
              </h3>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                Speech transcribed with faster-whisper and sentence-aligned boundary preservation.
              </p>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <CopyButton
                text={transcript.map(s => `[${s.start.toFixed(2)} - ${s.end.toFixed(2)}] ${s.text}`).join('\n')}
                label="Copy Transcript"
              />
              <button
                className="brutal-btn brutal-btn-secondary"
                style={{ padding: '0.4rem', border: '2px solid var(--border)' }}
                aria-label="Toggle transcript"
              >
                {showTranscript ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
              </button>
            </div>
          </div>

          {showTranscript && (
            <div style={{
              marginTop: '1.25rem',
              paddingTop: '1rem',
              borderTop: '2px solid var(--border)',
              maxHeight: '400px',
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: '0.5rem'
            }}>
              {transcript.map((s, idx) => (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    gap: '0.75rem',
                    padding: '0.5rem',
                    borderRadius: '8px',
                    backgroundColor: 'var(--color-foam)',
                    fontSize: '0.9rem'
                  }}
                >
                  <span style={{
                    fontFamily: 'monospace',
                    fontWeight: 700,
                    color: 'var(--color-caramel)',
                    whiteSpace: 'nowrap'
                  }}>
                    {s.start.toFixed(1)}s - {s.end.toFixed(1)}s
                  </span>
                  <span style={{ color: 'var(--text)' }}>
                    {s.text}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
