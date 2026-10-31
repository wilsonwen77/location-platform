import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default [
  {
    ignores: [
      "**/node_modules/**", "**/dist/**", "**/__pycache__/**",
      "qf/evidence/**", "**/backups*/**", "**/generated/**",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.mjs"],
    languageOptions: {
      globals: {
        process: "readonly", console: "readonly", URL: "readonly",
        Buffer: "readonly", fetch: "readonly",
      },
    },
  },
  { files: ["tests/contract/**/*.mjs"], rules: { "no-regex-spaces": "off" } },
  { files: ["scripts/preflight-review.mjs"], rules: { "no-useless-escape": "off" } },
];
