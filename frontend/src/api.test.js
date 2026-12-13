import { apiUrl } from './api';

const apiBase = process.env.REACT_APP_API_BASE;

afterEach(() => {
  if (apiBase === undefined) delete process.env.REACT_APP_API_BASE;
  else process.env.REACT_APP_API_BASE = apiBase;
});

test('uses same-origin paths when the API base is unset', () => {
  delete process.env.REACT_APP_API_BASE;
  expect(apiUrl('/models')).toBe('/models');
});

test('appends the route to the configured API origin', () => {
  process.env.REACT_APP_API_BASE = ' https://api.example.com/ ';
  expect(apiUrl('/pipelines/run')).toBe('https://api.example.com/pipelines/run');
});
