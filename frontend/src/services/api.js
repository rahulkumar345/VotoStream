import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
});

// Attach JWT to every request if available
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle 401 responses globally
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('access_token');
      localStorage.removeItem('user');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

// Auth
export const registerUser = (data) => api.post('/auth/register', data);
export const loginUser = (data) => api.post('/auth/login', data);
export const logoutUser = () => api.post('/auth/logout');
export const getMe = () => api.get('/auth/me');

// Polls
export const createPoll = (data) => api.post('/polls', data);
export const getPoll = (id) => api.get(`/polls/${id}`);
export const getMyPolls = () => api.get('/polls');
export const closePoll = (id) => api.patch(`/polls/${id}/close`);

// Votes
export const castVote = (pollId, optionId) =>
  api.post(`/polls/${pollId}/vote`, { option_id: optionId });
export const getResults = (pollId) => api.get(`/polls/${pollId}/results`);

// SSE stream URL (not through axios — direct EventSource)
export const getStreamUrl = (pollId) => `/api/polls/${pollId}/stream`;

export default api;
