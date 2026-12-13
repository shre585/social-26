import React, { useEffect, useState } from 'react';
import { Cpu, AlertTriangle, RefreshCw, CheckCircle2, ShieldCheck } from 'lucide-react';
import { api } from '../services/api';

export default function AIStatus({
  jobId = null,
  jobProvider = null,
  jobModel = null,
  jobAiStatus = null,
  warning = null,
  onAnalysisRetried = null,
  compact = false,
}) {
  const [statusInfo, setStatusInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [retryMsg, setRetryMsg] = useState('');
  const [retryErr, setRetryErr] = useState('');

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const res = await api.getAIStatus(false);
        if (active) setStatusInfo(res);
      } catch (e) {
        // Non-fatal
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => { active = false; };
  }, []);

  const handleRetry = async () => {
    if (!jobId) return;
    setRetrying(true);
    setRetryErr('');
    setRetryMsg('');
    try {
      const res = await api.retryAnalysis({ job_id: jobId });
      if (onAnalysisRetried) {
        onAnalysisRetried(res);
      }
      setRetryMsg(
        res.success
          ? `AI analysis succeeded using ${res.ai_provider?.toUpperCase()} (${res.ai_model || 'default'}).`
          : (res.warning || 'AI retry completed with fallback notice.')
      );
    } catch (err) {
      setRetryErr(err.message || 'AI retry failed');
    } finally {
      setRetrying(false);
    }
  };

  const activeProvider = jobProvider || statusInfo?.active_provider || 'mock';
  const activeModel = jobModel || statusInfo?.active_model;
  const isFallback = jobAiStatus === 'heuristic_fallback' || activeProvider === 'mock';
  const showWarning = Boolean(warning || isFallback);

  if (compact && loading) return null;

  return (
    <div className="brutal-card" style={{
      padding: compact ? '0.9rem 1.15rem' : '1.25rem 1.5rem',
      marginBottom: '1.75rem',
      background: showWarning ? 'var(--color-foam)' : 'var(--card-bg)',
    }}>
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '0.75rem',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
          {isFallback ? (
            <AlertTriangle size={20} color="var(--color-caramel)" />
          ) : (
            <Cpu size={20} color="var(--color-matcha)" />
          )}

          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
              <span style={{ fontFamily: 'var(--font-heading)', fontWeight: 800, fontSize: '0.96rem' }}>
                {isFallback ? 'Local Heuristic Fallback Mode' : `AI Engine Active: ${activeProvider.toUpperCase()}`}
              </span>

              {activeModel && (
                <span className="brutal-badge" style={{ fontSize: '0.72rem', textTransform: 'none' }}>
                  <ShieldCheck size={12} /> {activeModel}
                </span>
              )}

              {statusInfo && (
                <span className="brutal-badge" style={{
                  fontSize: '0.7rem',
                  backgroundColor: statusInfo.ai_enabled ? 'var(--color-matcha)' : 'var(--color-latte)',
                  color: '#1D110B',
                  textTransform: 'none',
                }}>
                  {statusInfo.ai_enabled ? 'API Ready' : 'No API Key'}
                </span>
              )}
            </div>

            {(warning || statusInfo?.warning) && (
              <p style={{ fontSize: '0.83rem', color: 'var(--text-muted)', marginTop: '3px', lineHeight: 1.4 }}>
                {warning || statusInfo?.warning}
              </p>
            )}
          </div>
        </div>

        {/* Provider Pills & Retry Button */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          {statusInfo?.providers && Object.entries(statusInfo.providers).map(([pname, pinfo]) => (
            <span
              key={pname}
              className="brutal-badge brutal-badge-chip"
              style={{
                fontSize: '0.68rem',
                textTransform: 'none',
                opacity: pinfo.configured ? 1 : 0.55,
              }}
              title={pinfo.note}
            >
              {pname}: {pinfo.configured ? 'configured' : 'unset'}
            </span>
          ))}

          {jobId && (
            <button
              type="button"
              onClick={handleRetry}
              disabled={retrying}
              className="brutal-btn brutal-btn-secondary"
              style={{ padding: '0.38rem 0.85rem', fontSize: '0.8rem', borderWidth: '2px' }}
            >
              <RefreshCw size={14} />
              <span>{retrying ? 'Retrying AI...' : 'Retry AI Analysis'}</span>
            </button>
          )}
        </div>
      </div>

      {retryMsg && (
        <div style={{
          marginTop: '0.75rem',
          padding: '0.5rem 0.75rem',
          borderRadius: '8px',
          border: '1.5px solid var(--border)',
          background: 'rgba(159, 184, 138, 0.25)',
          fontSize: '0.82rem',
          fontWeight: 700,
          display: 'flex',
          alignItems: 'center',
          gap: '0.4rem',
        }}>
          <CheckCircle2 size={15} color="var(--color-matcha)" />
          <span>{retryMsg}</span>
        </div>
      )}

      {retryErr && (
        <div style={{
          marginTop: '0.75rem',
          padding: '0.5rem 0.75rem',
          borderRadius: '8px',
          border: '1.5px solid var(--border)',
          background: 'var(--color-blush)',
          color: '#1D110B',
          fontSize: '0.82rem',
          fontWeight: 700,
        }}>
          ⚠️ {retryErr}
        </div>
      )}
    </div>
  );
}
