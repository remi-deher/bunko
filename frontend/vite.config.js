import { resolve } from 'node:path';
import preact from '@preact/preset-vite';
import { defineConfig } from 'vite';

// Deux pages : l'application (index.html) et la connexion (login.html), servies par FastAPI depuis dist/.
// En développement, `npm run dev` relaie /api vers le serveur Python (BUNKO_API, port 8000 par défaut).
const api = process.env.BUNKO_API || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [preact()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: { input: { app: resolve(import.meta.dirname, 'index.html'), login: resolve(import.meta.dirname, 'login.html') } },
  },
  server: { proxy: { '/api': { target: api, changeOrigin: false } } },
});
