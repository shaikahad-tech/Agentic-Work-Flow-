// llmNode.js
// Rebuilt on the BaseNode abstraction — the whole node is just this config.
// Now includes provider, model, temperature, and max_tokens fields so the
// backend can route to the right LLM API.

import { createContext, useContext } from 'react';
import { BaseNode } from './BaseNode';

export const DEFAULT_LLM_MODELS = {
  google: 'gemini-3.5-flash-lite',
  openai: 'gpt-4o-mini',
  anthropic: 'claude-haiku-4-5-20251001',
};
export const DEFAULT_MAX_TOKENS = 256;
export const ModelCatalog = createContext([DEFAULT_LLM_MODELS.google]);

const config = {
  title: 'LLM',
  icon: '✦',
  description: 'Query a large language model',
  inputs: [
    { id: 'system', label: 'system' },
    { id: 'prompt', label: 'prompt' },
  ],
  outputs: [{ id: 'response', label: 'response' }],
  fields: [
    {
      name: 'temperature',
      label: 'Temperature',
      type: 'text',
      placeholder: '0.7',
      default: '0.7',
    },
    {
      name: 'max_tokens',
      label: 'Max output tokens',
      type: 'number',
      default: DEFAULT_MAX_TOKENS,
    },
  ],
};

export const LLMNode = (props) => {
  const models = useContext(ModelCatalog);
  const selectedModel = props.data?.model;
  const options = [...new Set(selectedModel ? [...models, selectedModel] : models)];
  const modelField = {
    name: 'model',
    label: 'Model',
    type: 'select',
    options,
    default: models[0],
  };

  return <BaseNode {...props} config={{ ...config, fields: [modelField, ...config.fields] }} />;
};
