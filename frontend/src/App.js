import { useEffect, useState } from 'react';
import { PipelineToolbar } from './toolbar';
import { PipelineUI } from './ui';
import { SubmitButton } from './submit';
import { SettingsPanel } from './settings';
import { ModelCatalog } from './nodes/llmNode';

function App() {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [models, setModels] = useState([]);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/models', {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
      .then((response) => response.ok ? response.json() : {})
      .then(({ all_models }) => {
        if (Array.isArray(all_models)) setModels(all_models);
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
          <SubmitButton />
          <button
            className="btn btn-secondary btn-icon"
            onClick={() => setSettingsOpen(true)}
            title="API Key Settings"
          >
            ⚙
          </button>
        </div>
      </header>
      <PipelineToolbar />
      <ModelCatalog.Provider value={models}>
        <PipelineUI />
      </ModelCatalog.Provider>
      <SettingsPanel open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </div>
  );
}

export default App;
