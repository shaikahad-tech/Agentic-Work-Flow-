// settings.js
// API key management panel.
//
// Keys are stored in localStorage so they survive page refreshes, and are
// sent to the backend with every /pipelines/run request.  They are never
// persisted on the backend — only used in-memory for that request.

import { useState, useEffect } from 'react';

const STORAGE_KEY = 'agentic_api_keys';

const PROVIDERS = [
  {
    id: 'openai',
    label: 'OpenAI',
    placeholder: 'sk-...',
    hint: 'For OpenAI models',
    url: 'https://platform.openai.com/api-keys',
  },
  {
    id: 'anthropic',
    label: 'Anthropic',
    placeholder: 'sk-ant-...',
    hint: 'For Claude models',
    url: 'https://console.anthropic.com/settings/keys',
  },
  {
    id: 'google',
    label: 'Google',
    placeholder: 'AIza...',
    hint: 'For Gemini models',
    url: 'https://aistudio.google.com/app/apikey',
  },
];

const cleanKeys = (keys) => Object.fromEntries(
  PROVIDERS.map(({ id }) => [id, typeof keys?.[id] === 'string' ? keys[id].trim() : ''])
    .filter(([, value]) => value)
);

export const getApiKeys = () => {
  try {
    return cleanKeys(JSON.parse(localStorage.getItem(STORAGE_KEY)));
  } catch {
    return {};
  }
};

export const SettingsPanel = ({ open, onClose, onSave }) => {
  const [keys, setKeys] = useState(getApiKeys);

  useEffect(() => {
    if (open) {
      setKeys(getApiKeys());
    }
  }, [open]);

  const handleChange = (providerId, value) => {
    const updated = { ...keys, [providerId]: value };
    setKeys(updated);
  };

  const handleSave = () => {
    const saved = cleanKeys(keys);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
    onSave(saved);
  };

  const handleClear = (providerId) => {
    const updated = { ...keys };
    delete updated[providerId];
    setKeys(updated);
  };

  if (!open) return null;

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="settings-panel" onClick={(e) => e.stopPropagation()}>
        <div className="settings-header">
          <h2 className="modal-title">API Keys</h2>
          <button className="settings-close" aria-label="Close API keys" onClick={onClose}>✕</button>
        </div>
        <p className="settings-subtitle">
          Keys are stored in your browser's localStorage and sent with each
          pipeline run. They are never saved on the backend.
        </p>
        <div className="settings-fields">
          {PROVIDERS.map((p) => (
            <div key={p.id} className="settings-field">
              <div className="settings-field-header">
                <label className="settings-field-label" htmlFor={`key-${p.id}`}>{p.label}</label>
                <a
                  href={p.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="settings-field-link"
                >
                  Get key ↗
                </a>
              </div>
              <div className="settings-field-row">
                <input
                  id={`key-${p.id}`}
                  type="password"
                  className="settings-field-input"
                  value={keys[p.id] || ''}
                  onChange={(e) => handleChange(p.id, e.target.value)}
                  placeholder={p.placeholder}
                  autoComplete="off"
                />
                {keys[p.id] && (
                  <button
                    className="settings-field-clear"
                    onClick={() => handleClear(p.id)}
                    title="Clear"
                  >
                    ✕
                  </button>
                )}
              </div>
              <p className="settings-field-hint">{p.hint}</p>
            </div>
          ))}
        </div>
        <div className="settings-actions">
          <button className="btn btn-primary" onClick={handleSave}>
            Save keys
          </button>
        </div>
      </div>
    </div>
  );
};
