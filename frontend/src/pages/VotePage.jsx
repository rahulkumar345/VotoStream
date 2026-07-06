import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { getPoll, castVote } from '../services/api';

export default function VotePage() {
  const { pollId } = useParams();
  const navigate = useNavigate();
  const [poll, setPoll] = useState(null);
  const [selectedOption, setSelectedOption] = useState(null);
  const [loading, setLoading] = useState(true);
  const [voting, setVoting] = useState(false);
  const [error, setError] = useState('');
  const [voted, setVoted] = useState(false);

  useEffect(() => {
    getPoll(pollId)
      .then((res) => setPoll(res.data.data))
      .catch((err) => {
        setError(err.response?.data?.error?.message || 'Poll not found');
      })
      .finally(() => setLoading(false));
  }, [pollId]);

  const handleVote = async () => {
    if (!selectedOption) return;
    setVoting(true);
    setError('');

    try {
      await castVote(pollId, selectedOption);
      setVoted(true);
      // Redirect to results after short delay
      setTimeout(() => navigate(`/poll/${pollId}/results`), 1000);
    } catch (err) {
      const msg = err.response?.data?.error?.message || 'Failed to vote';
      setError(msg);
    } finally {
      setVoting(false);
    }
  };

  if (loading) {
    return (
      <div className="page-container">
        <div className="loading-spinner">Loading poll...</div>
      </div>
    );
  }

  if (error && !poll) {
    return (
      <div className="page-container">
        <div className="card error-card">
          <h2>Error</h2>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (voted) {
    return (
      <div className="page-container">
        <div className="card success-card">
          <div className="success-icon">✓</div>
          <h2>Vote Recorded!</h2>
          <p>Redirecting to results...</p>
        </div>
      </div>
    );
  }

  const isActive = poll.status === 'active';

  return (
    <div className="page-container">
      <div className="card vote-card">
        <div className="poll-header">
          <h2>{poll.title}</h2>
          {poll.creator_name && (
            <p className="poll-creator">by {poll.creator_name}</p>
          )}
          {poll.description && <p className="poll-description">{poll.description}</p>}
          {!isActive && <div className="status-badge closed">Poll Closed</div>}
        </div>

        {error && <div className="error-banner">{error}</div>}

        {isActive ? (
          <>
            <div className="options-list">
              {poll.options.map((opt) => (
                <label
                  key={opt.id}
                  className={`option-card ${selectedOption === opt.id ? 'selected' : ''}`}
                >
                  <input
                    type="radio"
                    name="option"
                    value={opt.id}
                    checked={selectedOption === opt.id}
                    onChange={() => setSelectedOption(opt.id)}
                  />
                  <span className="option-label">{opt.label}</span>
                </label>
              ))}
            </div>

            <button
              className="btn btn-primary btn-full"
              onClick={handleVote}
              disabled={!selectedOption || voting}
            >
              {voting ? 'Submitting...' : 'Cast Vote'}
            </button>
          </>
        ) : (
          <div className="poll-closed-msg">
            <p>This poll is no longer accepting votes.</p>
            <button
              className="btn btn-secondary"
              onClick={() => navigate(`/poll/${pollId}/results`)}
            >
              View Results
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
