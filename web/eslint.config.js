// Why it is built so: `.knowledge/architecture/lekto-reasons-web-build.md`.
import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import svelte from 'eslint-plugin-svelte';
import globals from 'globals';
import { defineConfig } from 'eslint/config';
import ts from 'typescript-eslint';

export default defineConfig(
	{
		ignores: ['build/', '.svelte-kit/', 'src/lib/paraglide/', 'src/lib/api/schema.ts']
	},
	js.configs.recommended,
	...ts.configs.recommended,
	...svelte.configs.recommended,
	prettier,
	...svelte.configs.prettier,
	{
		languageOptions: { globals: { ...globals.browser } }
	},
	{
		files: ['**/*.svelte', '**/*.svelte.ts'],
		languageOptions: {
			parserOptions: { projectService: true, extraFileExtensions: ['.svelte'], parser: ts.parser }
		}
	},
	{
		rules: {
			// Undefined names are left to TypeScript.
			'no-undef': 'off',
			// The app lives below the fixed base `/ui` (`#lib/base.ts`), and its links and `goto`
			// calls are built from it (`#lib/navigation.ts`), not by SvelteKit's `resolve()`.
			'svelte/no-navigation-without-resolve': 'off'
		}
	}
);
