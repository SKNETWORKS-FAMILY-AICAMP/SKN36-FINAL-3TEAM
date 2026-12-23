import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// TODO(PENDING): 관리자 웹 폴더(frontend/admin)와 배포 주소를 팀에서 정하면 맞춰서 수정
/** 관리자 웹. 회원 웹과 주소와 빌드 결과(dist-admin)가 다릅니다. */
export default defineConfig({
  root: 'admin',
  envDir: '..',
  publicDir: '../public',
  // 회원 웹 개발 서버와 같이 켤 수 있게 캐시를 나눕니다.
  cacheDir: '../node_modules/.vite-admin',
  build: { outDir: '../dist-admin', emptyOutDir: true },
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
    },
  },
})
