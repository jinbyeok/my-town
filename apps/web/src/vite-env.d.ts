/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 타일 릴리스 위치. 기본값 '/tiles' (개발 서버가 data/build/tiles 를 연결) */
  readonly VITE_TILES_BASE_URL?: string;
}
