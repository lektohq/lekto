import { fireEvent, render, screen } from '@testing-library/svelte';
import { expect, it, vi } from 'vitest';
import type * as appPart from '#lib/app-part.ts';
import { m } from '#lib/paraglide/messages.js';
import CodeEditor from './CodeEditor.svelte';

const file = vi.hoisted(() => ({ arrives: true }));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('#lib/app-part.ts', async (original) => {
	const { loadPart } = await original<typeof appPart>();
	return {
		loadPart: <T>(load: () => Promise<T>) =>
			loadPart(() =>
				file.arrives ? load() : Promise.reject(new TypeError('Failed to fetch the module'))
			)
	};
});

it('says below the text that the editor did not arrive, and loads it when asked', async () => {
	file.arrives = false;
	const text = 'Rechnung {{ contact }}';
	render(CodeEditor, { id: 'title', label: 'Titel', value: text, fields: [], maxlength: 500 });
	expect((await screen.findByRole('alert')).textContent).toContain(m.error_network());
	expect(document.querySelector('[data-slot="template-editor"]')?.textContent).toContain(text);
	expect(screen.queryByRole('textbox')).toBeNull();

	file.arrives = true;
	await fireEvent.click(screen.getByRole('button', { name: m.retry() }));
	expect(await screen.findByRole('textbox', { name: 'Titel' })).toHaveProperty('value', text);
	expect(screen.queryByRole('alert')).toBeNull();
});
