import { resolve } from 'node:path';
import preact from '@preact/preset-vite';
import { defineConfig } from 'vite';

// Trois pages : l'application (index.html), la connexion (login.html) et la configuration initiale (setup.html), servies par FastAPI depuis dist/.
// En développement, `npm run dev` relaie /api vers le serveur Python (BUNKO_API, port 8000 par défaut).
const api = process.env.BUNKO_API || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [preact()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rollupOptions: {
      input: {
        app: resolve(import.meta.dirname, 'index.html'),
        login: resolve(import.meta.dirname, 'login.html'),
        setup: resolve(import.meta.dirname, 'setup.html'),
      },
    },
  },
  server: { proxy: { '/api': { target: api, changeOrigin: false } } },
});
