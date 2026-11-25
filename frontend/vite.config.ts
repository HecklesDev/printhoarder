import { defineConfig } from 'vite'

const localServer = {
  host: '127.0.0.1',
  strictPort: true,
  proxy: { '/api': 'http://127.0.0.1:8000' },
}

export default defineConfig({
  server: { ...localServer, port: 5173 },
  preview: { ...localServer, port: 4173 },
})
