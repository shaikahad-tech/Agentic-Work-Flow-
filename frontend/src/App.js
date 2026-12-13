import { useEffect, useState } from 'react';
import { PipelineToolbar } from './toolbar';
import { PipelineUI } from './ui';
import { SubmitButton } from './submit';
import { getApiKeys, SettingsPanel } from './settings';
import { DEFAULT_LLM_MODELS, ModelCatalog } from './nodes/llmNode';
import { apiUrl } from './api';

function App() {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [apiKeys, setApiKeys] = useState(getApiKeys);
  const [catalog, setCatalog] = useState(null);
  const configuredProviders = Object.keys(DEFAULT_LLM_MODELS).filter((provider) => apiKeys[provider]);
  const models = configuredProviders.flatMap((provider) => [
    DEFAULT_LLM_MODELS[provider], ...(catalog?.providers?.[provider] ?? []),
  ]);
  const hasKey = configuredProviders.length > 0;

  useEffect(() => {
    const controller = new AbortController();
    fetch(apiUrl('/models'), {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => response.ok ? response.json() : {})
      .then((data) => {
        if (data.providers) setCatalog(data);
      })
      .catch(() => {
        // The LLM node can still use its default while the API is unavailable.
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-brand">
          <span className="app-logo">▲</span>
          <span className="app-name">Pipeline Builder</span>
        </div>
        <div className="header-actions">
          <SubmitButton apiKeys={apiKeys} defaultModel={models[0]} />
          <button
            className="btn btn-secondary btn-icon"
            onClick={() => setSettingsOpen(true)}
            title="API Key Settings"
          >
            ⚙
          </button>
        </div>
      </header>
      {hasKey ? (
        <>
          <PipelineToolbar enableApiRequests={catalog?.public_mode === false} />
          <ModelCatalog.Provider value={models}>
            <PipelineUI />
          </ModelCatalog.Provider>
        </>
      ) : (
        <main className="workflow-setup">
          <section className="workflow-setup-card">
            <h1>Add an API key to get started</h1>
            <p>Choose Gemini, OpenAI, or Anthropic. Then you can add and connect nodes to run a workflow.</p>
            <button className="btn btn-primary" onClick={() => setSettingsOpen(true)}>
              Add API key
            </button>
          </section>
        </main>
      )}
      <SettingsPanel
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSave={(keys) => {
          setApiKeys(keys);
          setSettingsOpen(false);
        }}
      />
    </div>
  );
}

export default App;
