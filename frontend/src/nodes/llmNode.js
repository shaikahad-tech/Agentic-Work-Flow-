// llmNode.js
// Rebuilt on the BaseNode abstraction — the whole node is just this config.
// Now includes provider, model, temperature, and max_tokens fields so the
// backend can route to the right LLM API.

import { createContext, useContext } from 'react';
import { BaseNode } from './BaseNode';

const DEFAULT_MODEL = 'gemini-3.5-flash-lite';
export const ModelCatalog = createContext([DEFAULT_MODEL]);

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
      label: 'Max Tokens',
      type: 'text',
      placeholder: '1000',
      default: '1000',
    },
  ],
};

export const LLMNode = (props) => {
  const models = useContext(ModelCatalog);
  const options = [...new Set([DEFAULT_MODEL, ...models, ...(props.data?.model ? [props.data.model] : [])])];
  const modelField = {
    name: 'model',
    label: 'Model',
    type: 'select',
    options,
    default: DEFAULT_MODEL,
  };

  return <BaseNode {...props} config={{ ...config, fields: [modelField, ...config.fields] }} />;
};
