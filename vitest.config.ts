import { defineConfig } from "vitest/config";

// Only the profile tests (TypeScript). The site JS tests run with node --test, the Python ones with pytest.
export default defineConfig({ test: { include: ["tests/profiles/**/*.test.ts"] } });
