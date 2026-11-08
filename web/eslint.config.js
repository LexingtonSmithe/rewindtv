import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist', 'backoffice-dist', 'public', 'node_modules', '.wrangler', 'playwright-report', 'test-results'] },
  js.configs.recommended,
  ...tseslint.configs.strict,
  prettier,
  {
    languageOptions: { globals: globals.browser },
    rules: {
      // tsconfig has noUncheckedIndexedAccess on, so `list[i]!` after a bounds check is the normal idiom.
      '@typescript-eslint/no-non-null-assertion': 'off',
    },
  },
  // The end-to-end tests and their configs run in Node (Playwright), with page code passed to the browser.
  {
    files: ['e2e/**', 'playwright.config.ts', 'vite.e2e.config.ts'],
    languageOptions: { globals: { ...globals.node, ...globals.browser } },
  },
);
