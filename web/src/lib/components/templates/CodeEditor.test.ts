import { fireEvent, render, screen } from '@testing-library/svelte';
import { expect, it, vi } from 'vitest';
import type * as appPart from '#lib/app-part.ts';
import { mountTemplateEditor } from '#lib/templates/codemirror.ts';
import { m } from '#lib/paraglide/messages.js';
import { settled } from '#lib/testing/time.ts';
import CodeEditor from './CodeEditor.svelte';

const file = vi.hoisted(() => ({ arrives: true }));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
// The text area of the component tests, each mount seen.
vi.mock('#lib/templates/codemirror.ts', async () => {
	const fake = await import('#lib/testing/fake-template-editor.ts');
	return { ...fake, mountTemplateEditor: vi.fn(fake.mountTemplateEditor) };
});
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

const rule = { id: 'title', label: 'Titel', value: '', fields: [], maxlength: 500 };

it('completes the answers of the steps before it', async () => {
	vi.mocked(mountTemplateEditor).mockClear();
	render(CodeEditor, { ...rule, steps: ['pruefen'] });
	await screen.findByRole('textbox', { name: 'Titel' });
	const [{ completions }] = vi.mocked(mountTemplateEditor).mock.lastCall!;
	expect(completions().names.map(({ name }) => name)).toContain('steps.pruefen');
});

it('mounts no editor for a field that is gone before it arrived', async () => {
	vi.mocked(mountTemplateEditor).mockClear();
	render(CodeEditor, rule).unmount();
	await settled();
	expect(mountTemplateEditor).not.toHaveBeenCalled();
});
