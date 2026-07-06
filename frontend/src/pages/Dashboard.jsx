import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getMyPolls, closePoll } from '../services/api';
import { useAuth } from '../context/AuthContext';

export default function Dashboard() {
  const [polls, setPolls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const { user } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    getMyPolls()
      .then((res) => setPolls(res.data.data))
      .catch((err) => setError(err.response?.data?.error?.message || 'Failed to load polls'))
      .finally(() => setLoading(false));
  }, []);

  const handleClose = async (pollId) => {
    if (!window.confirm('Are you sure you want to close this poll? This cannot be undone.')) {
      return;
    }
    try {
      await closePoll(pollId);
      setPolls(polls.map((p) => (p.id === pollId ? { ...p, status: 'closed' } : p)));
    } catch (err) {
      setError(err.response?.data?.error?.message || 'Failed to close poll');
    }
  };

  if (loading) {
    return (
      <div className="page-container">
        <div className="loading-spinner">Loading your polls...</div>
      </div>
    );
  }

  return (
    <div className="page-container">
      <div className="dashboard-header">
        <div>
          <h2>My Polls</h2>
          <p>Welcome back, {user?.display_name}</p>
        </div>
        <Link to="/create" className="btn btn-primary">
          + Create Poll
        </Link>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {polls.length === 0 ? (
        <div className="card empty-state">
          <h3>No polls yet</h3>
          <p>Create your first poll to get started!</p>
          <Link to="/create" className="btn btn-primary">
            Create Poll
          </Link>
        </div>
      ) : (
        <div className="polls-grid">
          {polls.map((poll) => (
            <div key={poll.id} className="card poll-card">
              <div className="poll-card-header">
                <h3>{poll.title}</h3>
                <div className={`status-badge ${poll.status}`}>{poll.status}</div>
              </div>

              {poll.description && (
                <p className="poll-card-desc">{poll.description}</p>
              )}

              <div className="poll-card-meta">
                <span>{poll.options?.length || 0} options</span>
                <span>Created {new Date(poll.created_at).toLocaleDateString()}</span>
              </div>

              <div className="poll-card-actions">
                <Link to={`/poll/${poll.id}/results`} className="btn btn-secondary btn-sm">
                  Results
                </Link>
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    const url = `${window.location.origin}/poll/${poll.id}/vote`;
                    navigator.clipboard.writeText(url);
                  }}
                >
                  Share
                </button>
                {poll.status === 'active' && (
                  <button
                    className="btn btn-danger btn-sm"
                    onClick={() => handleClose(poll.id)}
                  >
                    Close
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
