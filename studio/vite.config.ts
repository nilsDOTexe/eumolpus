import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// `npm run dev` serves Studio on :5173 and forwards the API to `slidesync serve` on :8080.
const backend = 'http://127.0.0.1:8080';

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../slidesync/server/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 800,
    license: { fileName: 'THIRD_PARTY_LICENSES.md' }, // licenses of the bundled npm packages (React)
  },
  server: { proxy: { '/api': backend, '/lessons': backend, '/_ss': backend } },
});
