import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const FRONTEND_DIR = import.meta.dirname;
const SHARED_DIR = path.resolve(FRONTEND_DIR, "../3-Shared");

// CSSのクラス名を、検証画面から直すファイルが分かる形にする
//   部品: c + 階層1桁 + 部品2桁 - ファイル名 - クラス名(例: c101-Button-button)
//   共通のクラス(styles/): shared-ファイル名-クラス名 / それ以外: app-クラス名
function generateScopedName(className: string, cssFilePath: string): string {
  const fileName = path.basename(cssFilePath).replace(".module.css", "");
  const componentId = cssFilePath.match(/components\/(\d)-[^/]+\/(\d{2})-/);
  if (componentId) return `c${componentId[1]}${componentId[2]}-${fileName}-${className}`;
  if (cssFilePath.includes("/styles/")) return `shared-${fileName}-${className}`;
  return `app-${className}`;
}

// この PC で動いている ML(ML_ROLE)と、もう一方の ML の場所。
//   個人用: ML_PERSONAL_URL(既定は、この PC が個人用ならこの PC、そうでなければ localhost:8001)
//   全体用: ML_GLOBAL_URL  (既定は、この PC が全体用ならこの PC、そうでなければ localhost:8002)
//   ML_GLOBAL_URL は、個人用が作業終了のデータを送る先(ML のバックエンド)と同じ値を使える
const LOCAL_ROLE = process.env.ML_ROLE === "global" ? "global" : "personal";
const LOCAL_BACKEND = `http://localhost:${process.env.ML_BACKEND_PORT ?? 8000}`;
const PERSONAL_BACKEND = process.env.ML_PERSONAL_URL ?? (LOCAL_ROLE === "personal" ? LOCAL_BACKEND : "http://localhost:8001");
const GLOBAL_BACKEND = process.env.ML_GLOBAL_URL ?? (LOCAL_ROLE === "global" ? LOCAL_BACKEND : "http://localhost:8002");
const toApiPath = (prefix: string) => (requestPath: string) => requestPath.replace(prefix, "/api");

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": path.resolve(FRONTEND_DIR, "src"), "@shared": SHARED_DIR },
  },
  define: { __DEFAULT_ML_TARGET__: JSON.stringify(LOCAL_ROLE) },
  css: { modules: { generateScopedName } },
  server: {
    // 3-Shared/(API一覧など)は、フロントの外にあるので、読めるようにする
    fs: { allow: [FRONTEND_DIR, SHARED_DIR] },
    // バックエンド(FastAPI)へ中継して、CORSを意識しなくてよくする
    // 画面は /api-personal/... と /api-global/... を呼ぶ。中継するとき、バックエンド側の /api/... に直す
    proxy: {
      "/api-personal": { target: PERSONAL_BACKEND, changeOrigin: true, rewrite: toApiPath("/api-personal") },
      "/api-global": { target: GLOBAL_BACKEND, changeOrigin: true, rewrite: toApiPath("/api-global") },
    },
  },
});
