import '@testing-library/jest-dom';
import { act, fireEvent, render, screen } from '@testing-library/react';
import App from './App';
import { useStore } from './store';

jest.mock('./ui', () => ({
  PipelineUI: () => <div>Workflow canvas</div>,
}));

const originalFetch = global.fetch;
const nodes = [
  { id: 'input-1', type: 'customInput', data: { inputValue: 'Hello' } },
  { id: 'llm-1', type: 'llm', data: {} },
];
const edges = [{ source: 'input-1', target: 'llm-1' }];

beforeEach(() => {
  global.fetch = jest.fn(async (url) => ({
    ok: true,
    json: async () => ({
      '/models': { providers: { openai: ['gpt-4o-mini'] }, public_mode: true },
      '/pipelines/parse': { is_dag: true, num_nodes: 2, num_edges: 1 },
      '/pipelines/run': {
        status: 'success',
        outputs: { 'llm-1': 'Rendered output' },
        final_output: 'Rendered output',
        execution_order: ['llm-1'],
      },
    })[url],
  }));
});

afterEach(() => {
  global.fetch = originalFetch;
  localStorage.clear();
  useStore.setState({ nodes: [], edges: [] });
});

test('requires a saved API key and a connected graph before an explicit run', async () => {
  render(<App />);
  const runButton = screen.getByRole('button', { name: /Run pipeline/ });

  expect(screen.getByRole('heading', { name: /Add an API key/ })).toBeVisible();
  expect(screen.queryByText('Workflow canvas')).toBeNull();
  expect(runButton).toBeDisabled();

  fireEvent.click(screen.getByRole('button', { name: 'Add API key' }));
  fireEvent.change(screen.getByLabelText('OpenAI'), { target: { value: '   ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save keys' }));
  expect(screen.queryByText('Workflow canvas')).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Add API key' }));
  fireEvent.change(screen.getByLabelText('OpenAI'), { target: { value: ' test-key ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save keys' }));
  expect(screen.getByText('Workflow canvas')).toBeVisible();
  expect(runButton).toBeDisabled();

  act(() => useStore.setState({ nodes, edges }));
  expect(runButton).toBeEnabled();
  expect(global.fetch).not.toHaveBeenCalledWith('/pipelines/run', expect.anything());

  fireEvent.click(runButton);
  expect(await screen.findByRole('heading', { name: 'Pipeline executed' })).toBeVisible();
  expect(screen.getAllByText('Rendered output')).toHaveLength(2);
  expect(global.fetch).toHaveBeenCalledWith('/pipelines/run', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({
      nodes: [nodes[0], { ...nodes[1], data: { model: 'gpt-4o-mini', max_tokens: 256 } }],
      edges,
      api_keys: { openai: 'test-key' },
    }),
  }));
});

test('analyzes a connected graph through the same-origin API', async () => {
  localStorage.setItem('agentic_api_keys', JSON.stringify({ google: 'test-key' }));
  useStore.setState({ nodes, edges });

  render(<App />);
  fireEvent.click(screen.getByRole('button', { name: 'Analyze' }));

  expect(await screen.findByRole('heading', { name: 'Pipeline analyzed' })).toBeVisible();
  expect(global.fetch).toHaveBeenCalledWith('/pipelines/parse', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({ nodes, edges }),
  }));
});
