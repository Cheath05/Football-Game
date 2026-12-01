// Adapted from footsim frontend/src/vite-env.d.ts @124b08b
/// <reference types="vite/client" />

// Stamped into the page at build time by vite.config.ts.
declare const __BUILD_VERSION__: string // MAJOR.MINOR ("0.12") it was built at, or "unknown"
declare const __BUILD_COMMIT__: string // short hash of the commit it was built from, or "unknown"
declare const __BUILD_TIME__: string // ISO 8601
