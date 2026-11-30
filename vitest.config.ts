import { defineConfig } from "vitest/config";
import { useTempDir } from "./scripts/temp-dir.mjs";

useTempDir(); // TEMP_DIR (.env): the tests' temp files go there

// Tests run in Node against the Firestore emulator (npm test starts it).
export default defineConfig({
  test: {
    include: ["tests/**/*.test.ts"],
    environment: "node",
    testTimeout: 20000,
    fileParallelism: false,
    // Fake values, not keys: CI has no .env, and getAuth throws at import without an API key. They also keep a local
    // run off the real project.
    env: {
      VITE_FIREBASE_API_KEY: "test-key",
      VITE_FIREBASE_AUTH_DOMAIN: "localhost",
      VITE_FIREBASE_PROJECT_ID: "demo-agent-dashboard",
      VITE_FIREBASE_APP_ID: "test-app",
    },
  },
});
