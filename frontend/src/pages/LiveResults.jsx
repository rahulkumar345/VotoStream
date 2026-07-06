import { useState, useEffect, useMemo } from 'react';
import { useParams, Link } from 'react-router-dom';
import { getPoll, getResults, getStreamUrl } from '../services/api';
import { useSSE } from '../hooks/useSSE';

const COLORS = [
  '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e',
  '#f97316', '#eab308', '#22c55e', '#14b8a6',
  '#06b6d4', '#3b82f6', '#a855f7', '#e11d48',
];

export default function LiveResults() {
  const { pollId } = useParams();
  const [poll, setPoll] = useState(null);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);

  const streamUrl = useMemo(() => getStreamUrl(pollId), [pollId]);
  const { data: sseData, isConnected } = useSSE(streamUrl, true);

  // Initial fetch
  useEffect(() => {
    Promise.all([getPoll(pollId), getResults(pollId)])
      .then(([pollRes, resultsRes]) => {
        setPoll(pollRes.data.data);
        setResults(resultsRes.data.data);
      })
      .catch((err) => setError(err.response?.data?.error?.message || 'Failed to load'))
      .finally(() => setLoading(false));
  }, [pollId]);

  // Update from SSE — use the payload directly (no extra HTTP request)
  useEffect(() => {
    if (sseData?.type === 'vote_update' && sseData.options && sseData.total !== undefined) {
      setResults({
        poll_id: sseData.poll_id,
        options: sseData.options,
        total: sseData.total,
      });
    }
  }, [sseData]);

  const copyShareLink = () => {
    const url = `${window.location.origin}/poll/${pollId}/vote`;
    navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (loading) {
    return (
      <div className="page-container">
        <div className="loading-spinner">Loading results...</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="page-container">
        <div className="card error-card">
          <h2>Error</h2>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  const total = results?.total || 0;
  const optionMap = {};
  if (poll?.options) {
    poll.options.forEach((opt) => {
      optionMap[opt.id] = opt;
    });
  }

  // Sort options by vote count (descending)
  const sortedOptions = poll?.options
    ? [...poll.options].sort((a, b) => {
        const countA = results?.options?.[a.id] || 0;
        const countB = results?.options?.[b.id] || 0;
        return countB - countA;
      })
    : [];

  return (
    <div className="page-container">
      <div className="card results-card">
        <div className="results-header">
          <div>
            <h2>{poll.title}</h2>
            {poll.creator_name && (
              <p className="poll-creator">by {poll.creator_name}</p>
            )}
            {poll.description && <p className="poll-description">{poll.description}</p>}
          </div>
          <div className="results-meta">
            <div className={`status-badge ${poll.status}`}>{poll.status}</div>
            <div className={`sse-indicator ${isConnected ? 'connected' : 'disconnected'}`}>
              <span className="sse-dot"></span>
              {isConnected ? 'Live' : 'Connecting...'}
            </div>
          </div>
        </div>

        <div className="total-votes">
          <span className="total-count">{total.toLocaleString()}</span>
          <span className="total-label">total votes</span>
        </div>

        <div className="results-bars">
          {sortedOptions.map((opt, i) => {
            const count = results?.options?.[opt.id] || 0;
            const percentage = total > 0 ? (count / total) * 100 : 0;
            const color = COLORS[i % COLORS.length];

            return (
              <div key={opt.id} className="result-row">
                <div className="result-label">
                  <span className="option-name">{opt.label}</span>
                  <span className="option-stats">
                    {count.toLocaleString()} votes · {percentage.toFixed(1)}%
                  </span>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{
                      width: `${percentage}%`,
                      backgroundColor: color,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        <div className="results-actions">
          <button className="btn btn-secondary" onClick={copyShareLink}>
            {copied ? '✓ Copied!' : '🔗 Copy Vote Link'}
          </button>
          <Link to={`/poll/${pollId}/vote`} className="btn btn-primary">
            Vote on This Poll
          </Link>
        </div>
      </div>
    </div>
  );
}
