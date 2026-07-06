import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { createPoll } from '../services/api';

export default function CreatePoll() {
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [options, setOptions] = useState(['', '']);
  const [closesAt, setClosesAt] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const addOption = () => {
    if (options.length >= 20) return;
    setOptions([...options, '']);
  };

  const removeOption = (index) => {
    if (options.length <= 2) return;
    setOptions(options.filter((_, i) => i !== index));
  };

  const updateOption = (index, value) => {
    const updated = [...options];
    updated[index] = value;
    setOptions(updated);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    const filteredOptions = options.filter((o) => o.trim());
    if (filteredOptions.length < 2) {
      setError('At least 2 non-empty options required');
      return;
    }

    setLoading(true);
    try {
      const payload = {
        title: title.trim(),
        description: description.trim() || undefined,
        options: filteredOptions.map((label) => ({ label: label.trim() })),
      };
      if (closesAt) {
        payload.closes_at = new Date(closesAt).toISOString();
      }

      const res = await createPoll(payload);
      navigate(`/poll/${res.data.data.id}/results`);
    } catch (err) {
      const msg = err.response?.data?.error?.message || 'Failed to create poll';
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="page-container">
      <div className="card create-poll-card">
        <h2>Create a New Poll</h2>

        {error && <div className="error-banner">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label htmlFor="title">Question</label>
            <input
              id="title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="What do you want to ask?"
              maxLength={500}
              required
            />
          </div>

          <div className="form-group">
            <label htmlFor="description">Description (optional)</label>
            <textarea
              id="description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Add more context..."
              maxLength={2000}
              rows={3}
            />
          </div>

          <div className="form-group">
            <label>Options</label>
            {options.map((opt, i) => (
              <div key={i} className="option-row">
                <input
                  type="text"
                  value={opt}
                  onChange={(e) => updateOption(i, e.target.value)}
                  placeholder={`Option ${i + 1}`}
                  maxLength={200}
                  required
                />
                {options.length > 2 && (
                  <button
                    type="button"
                    className="btn btn-icon btn-remove"
                    onClick={() => removeOption(i)}
                    title="Remove option"
                  >
                    ✕
                  </button>
                )}
              </div>
            ))}
            {options.length < 20 && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={addOption}>
                + Add Option
              </button>
            )}
          </div>

          <div className="form-group">
            <label htmlFor="closesAt">Auto-close at (optional)</label>
            <input
              id="closesAt"
              type="datetime-local"
              value={closesAt}
              onChange={(e) => setClosesAt(e.target.value)}
            />
          </div>

          <button type="submit" className="btn btn-primary btn-full" disabled={loading}>
            {loading ? 'Creating...' : 'Create Poll'}
          </button>
        </form>
      </div>
    </div>
  );
}
