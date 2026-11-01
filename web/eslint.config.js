import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist', 'public', 'node_modules'] },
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
);
