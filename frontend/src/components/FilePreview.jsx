import React, { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, X, Download } from 'lucide-react';
import SpeedControl from './SpeedControl';
import SpeedPreview from './SpeedPreview';
import { api, resolveApiUrl } from '../services/api';

export default function FilePreview({ fileData, rawFile, onClear }) {
  const { job_id, filename, kind, size_mb, duration } = fileData;

  const [previewSpeed, setPreviewSpeed] = useState(1.0);
  const [preservePitch, setPreservePitch] = useState(true);
  const [isApplying, setIsApplying] = useState(false);
  const [appliedOutput, setAppliedOutput] = useState(null);
  const [speedStatus, setSpeedStatus] = useState('');
  const [speedError, setSpeedError] = useState('');
  const [detectedDuration, setDetectedDuration] = useState(duration || 0);

  const objectUrl = useMemo(() => {
    if (rawFile) {
      try {
        return URL.createObjectURL(rawFile);
      } catch (e) {
        return null;
      }
    }
    return null;
  }, [rawFile]);

  useEffect(() => {
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [objectUrl]);

  // Fallback to server file URL for URL-imported videos
  const mediaSrc = appliedOutput?.url
    ? resolveApiUrl(appliedOutput.url)
    : (objectUrl || (job_id && filename ? resolveApiUrl(`/api/download/${job_id}/${encodeURIComponent(filename)}`) : null));
  const renderedSpeed = appliedOutput?.speed || 1.0;
  const effectiveDuration = detectedDuration || appliedOutput?.original_duration || 0;

  useEffect(() => {
    if (!duration && mediaSrc && (kind === 'video' || kind === 'audio')) {
      const el = document.createElement(kind === 'audio' ? 'audio' : 'video');
      el.preload = 'metadata';
      el.src = mediaSrc;
      el.onloadedmetadata = () => {
        if (Number.isFinite(el.duration) && el.duration > 0) {
          setDetectedDuration(el.duration);
        }
      };
    } else if (duration) {
      setDetectedDuration(duration);
    }
  }, [duration, mediaSrc, kind]);

  const handleApplyOriginalSpeed = async (spd, pitch) => {
    if (!job_id) return;
    setIsApplying(true);
    setSpeedError('');
    setSpeedStatus('');
    try {
      const res = await api.applySpeed({
        job_id,
        clip_id: 'original',
        speed: spd,
        preserve_pitch: pitch,
      });
      setAppliedOutput(res);
      setSpeedStatus(
        `Original ${kind} exported at ${res.speed}x (${res.adjusted_duration.toFixed(1)}s verified via ffprobe).`
      );
    } catch (err) {
      setSpeedError(err.message || 'Failed to apply speed to original media');
    } finally {
      setIsApplying(false);
    }
  };

  return (
    <div className="brutal-card" style={{
      padding: '1.25rem',
      marginBottom: '2rem',
      backgroundColor: 'var(--color-foam)'
    }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: '1rem',
        paddingBottom: '0.75rem',
        borderBottom: '2px solid var(--border)'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
          <CheckCircle2 size={20} color="var(--color-matcha)" />
          <span style={{ fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: '1rem' }}>
            Source Content Loaded
          </span>
          <span className="brutal-badge" style={{ backgroundColor: 'var(--color-latte)' }}>
            {kind.toUpperCase()}
          </span>
          {effectiveDuration > 0 && (
            <span className="brutal-badge brutal-badge-time" style={{ textTransform: 'none' }}>
              {effectiveDuration.toFixed(1)}s
            </span>
          )}
        </div>

        <button
          onClick={onClear}
          className="brutal-btn brutal-btn-secondary"
          style={{
            padding: '0.35rem 0.65rem',
            fontSize: '0.8rem',
            borderWidth: '2px',
            boxShadow: '2px 2px 0 var(--border)'
          }}
          title="Remove file"
        >
          <X size={14} />
          <span>Change</span>
        </button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: (kind === 'video' || kind === 'audio') && mediaSrc ? 'repeat(auto-fit, minmax(280px, 1fr))' : '1fr', gap: '1.25rem', alignItems: 'start' }}>
        {/* Live Speed Media Preview */}
        {(kind === 'video' || kind === 'audio') && mediaSrc && (
          <div>
            <SpeedPreview
              src={mediaSrc}
              kind={kind}
              speed={previewSpeed}
              renderedSpeed={renderedSpeed}
              preservePitch={preservePitch}
              originalDuration={effectiveDuration}
              aspectRatio="16/9"
              maxWidth="100%"
            />
            {appliedOutput?.download && (
              <div style={{ marginTop: '0.65rem', textAlign: 'center' }}>
                <a
                  href={resolveApiUrl(appliedOutput.download)}
                  download
                  className="brutal-btn brutal-btn-matcha"
                  style={{ padding: '0.4rem 0.9rem', fontSize: '0.82rem', textDecoration: 'none' }}
                >
                  <Download size={14} />
                  <span>Download Original ({appliedOutput.speed}x)</span>
                </a>
              </div>
            )}
          </div>
        )}

        {/* Metadata + Original Speed Control */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div>
            <h4 style={{ fontSize: '1.05rem', marginBottom: '0.25rem', wordBreak: 'break-all' }}>
              {filename}
            </h4>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.88rem' }}>
              File Size: <strong>{size_mb} MB</strong>
            </p>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.82rem', marginTop: '0.25rem' }}>
              {kind === 'video' && '🎥 Full video with auto-extracted audio, Whisper timestamps, and topic segmentation.'}
              {kind === 'audio' && '🎙️ Audio will be transcribed, sliced into topic clips, and rendered with waveforms.'}
              {kind === 'document' && '📄 Text will be extracted, synthesized into key concepts, carousels, and articles.'}
              {kind === 'text' && '📝 Content will be analyzed into social summaries, threads, and carousels.'}
            </p>
          </div>

          {(kind === 'video' || kind === 'audio') && (
            <SpeedControl
              title="Original Media Speed Preview & Export"
              compact
              speed={previewSpeed}
              onSpeedChange={setPreviewSpeed}
              preservePitch={preservePitch}
              onPreservePitchChange={setPreservePitch}
              originalDuration={effectiveDuration}
              appliedSpeed={appliedOutput?.speed || 1.0}
              appliedDuration={appliedOutput?.adjusted_duration || null}
              onApplySpeed={handleApplyOriginalSpeed}
              onResetSpeed={() => {
                setAppliedOutput(null);
                setSpeedStatus('');
                setSpeedError('');
              }}
              isApplying={isApplying}
              applyLabel="Export Original at Speed"
              statusMessage={speedStatus}
              errorMessage={speedError}
            />
          )}
        </div>
      </div>
    </div>
  );
}
