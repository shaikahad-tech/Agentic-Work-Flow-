import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import { SubmitButton } from './submit';

const originalFetch = global.fetch;

afterEach(() => {
  global.fetch = originalFetch;
  localStorage.clear();
});

test('analyzes a graph through the same-origin API', async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ is_dag: true, num_nodes: 0, num_edges: 0 }),
  });

  render(<SubmitButton />);
  fireEvent.click(screen.getByRole('button', { name: 'Analyze' }));

  expect(await screen.findByRole('heading', { name: 'Pipeline analyzed' })).toBeVisible();
  expect(global.fetch).toHaveBeenCalledWith('/pipelines/parse', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({ nodes: [], edges: [] }),
  }));
});

test('runs the graph with browser-configured keys and displays its output', async () => {
  const apiKeys = { google: 'test-key' };
  localStorage.setItem('agentic_api_keys', JSON.stringify(apiKeys));
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      status: 'success',
      outputs: { 'output-1': 'Rendered output' },
      final_output: 'Rendered output',
      execution_order: ['output-1'],
    }),
  });

  render(<SubmitButton />);
  fireEvent.click(screen.getByRole('button', { name: /Run pipeline/ }));

  expect(await screen.findByRole('heading', { name: 'Pipeline executed' })).toBeVisible();
  expect(screen.getAllByText('Rendered output')).toHaveLength(2);
  expect(global.fetch).toHaveBeenCalledWith('/pipelines/run', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({ nodes: [], edges: [], api_keys: apiKeys }),
  }));
});
