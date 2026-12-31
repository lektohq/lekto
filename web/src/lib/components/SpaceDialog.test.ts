import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import SpaceDialog from './SpaceDialog.svelte';

describe('SpaceDialog', () => {
	it('fills its fields when it opens, not again while one types', async () => {
		const user = userEvent.setup();
		const props = {
			open: true,
			title: 'Space',
			initialName: 'Haushalt',
			initialDescription: 'Miete und Strom',
			onsubmit: vi.fn()
		};
		const shown = render(SpaceDialog, props);
		const name = (await screen.findByLabelText(m.field_name())) as HTMLInputElement;
		expect(name.value).toBe('Haushalt');
		const described = screen.getByLabelText(m.space_description()) as HTMLTextAreaElement;
		expect(described.value).toBe('Miete und Strom');
		await user.clear(name);
		await user.type(name, 'Familie');
		await shown.rerender({ ...props, initialName: 'Haushalt neu' });
		expect(name.value).toBe('Familie');
		await shown.rerender({ ...props, initialName: 'Haushalt neu', open: false });
		await shown.rerender({ ...props, initialName: 'Haushalt neu', open: true });
		expect(((await screen.findByLabelText(m.field_name())) as HTMLInputElement).value).toBe(
			'Haushalt neu'
		);
	});

	it('saves the description of a personal space, which has no name to give; a named one needs it', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {});
		const save = () => screen.getByRole<HTMLButtonElement>('button', { name: m.save() });
		const { unmount } = render(SpaceDialog, { open: true, title: 'Space', onsubmit });
		expect(save().disabled).toBe(true);
		unmount();
		render(SpaceDialog, { open: true, title: 'Personal', named: false, onsubmit });
		await user.type(screen.getByLabelText(m.space_description()), 'Meine Post');
		await user.click(save());
		expect(onsubmit).toHaveBeenCalledExactlyOnceWith('', 'Meine Post');
	});
});
