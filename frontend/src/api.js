export const apiUrl = (path) => {
  const base = (process.env.REACT_APP_API_BASE ?? '').trim().replace(/\/+$/, '');
  return `${base}${path}`;
};
