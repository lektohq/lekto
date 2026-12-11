import { render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import LensChanges from './LensChanges.svelte';

function changes(problem?: string) {
	const onsave = vi.fn();
	const onsaveas = vi.fn();
	const ondiscard = vi.fn();
	render(LensChanges, { name: 'Steuer', problem, onsave, onsaveas, ondiscard });
	return { onsave, onsaveas, ondiscard };
}

describe('the changes of a lens', () => {
	it('offers to keep them, to make a new lens of them or to discard them', async () => {
		const user = userEvent.setup();
		const { onsave, onsaveas, ondiscard } = changes();
		await user.click(screen.getByRole('button', { name: m.lens_save_into({ name: 'Steuer' }) }));
		await user.click(screen.getByRole('button', { name: m.lens_save_as() }));
		await user.click(screen.getByRole('button', { name: m.lens_discard() }));
		expect([onsave, onsaveas, ondiscard].map((fn) => fn.mock.calls.length)).toEqual([1, 1, 1]);
	});

	it('says why they cannot be kept, and still lets them go', async () => {
		const user = userEvent.setup();
		const { onsave, onsaveas, ondiscard } = changes(m.lens_conditions_unreadable());
		expect(screen.getByText(m.lens_conditions_unreadable())).toBeTruthy();
		const keep = screen.getByRole('button', { name: m.lens_save_into({ name: 'Steuer' }) });
		const as = screen.getByRole('button', { name: m.lens_save_as() });
		await user.click(keep);
		await user.click(as);
		await user.click(screen.getByRole('button', { name: m.lens_discard() }));
		expect([onsave, onsaveas, ondiscard].map((fn) => fn.mock.calls.length)).toEqual([0, 0, 1]);
	});
});
