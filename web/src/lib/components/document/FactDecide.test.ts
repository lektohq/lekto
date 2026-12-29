import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { KeptFact } from '#lib/facts.ts';
import { m } from '#lib/paraglide/messages.js';
import { isOff } from '#lib/testing/greyed.ts';
import FactDecide from './FactDecide.svelte';

const fact: KeptFact = {
	kind: 'invoice_number',
	value: '4711',
	written: '4711',
	origins: ['pattern'],
	state: 'found',
	holder: null
};

describe('FactDecide', () => {
	it('keeps what the person typed when the facts load again', async () => {
		const user = userEvent.setup();
		const props = { fact, ondecide: vi.fn(), oncancel: vi.fn() };
		const { rerender } = render(FactDecide, { props });
		const input = screen.getByRole('textbox', { name: m.facts_decide_value() });
		await user.clear(input);
		await user.type(input, '4712');
		await rerender({ ...props, fact: { ...fact } });
		expect((input as HTMLInputElement).value).toBe('4712');
		// Another fact starts anew.
		await rerender({ ...props, fact: { ...fact, value: 'M77', written: 'M-77' } });
		expect((input as HTMLInputElement).value).toBe('M-77');
	});

	it('corrects the value without the blanks around it, at the contact too where that is wanted', async () => {
		const user = userEvent.setup();
		const ondecide = vi.fn();
		const props = { fact, contact: 'Muster GmbH', ondecide, oncancel: vi.fn() };
		render(FactDecide, { props });
		const input = screen.getByRole('textbox', { name: m.facts_decide_value() });
		const save = screen.getByRole('button', { name: m.facts_decide_save() });
		const atContact = () =>
			screen.queryByRole('checkbox', {
				name: m.facts_decide_at_contact({ contact: 'Muster GmbH' })
			});
		// Blanks change nothing.
		await user.type(input, ' ');
		expect(isOff(save)).toBe(true);
		expect(atContact()).toBeNull();
		await user.type(input, '2 ');
		await user.click(atContact()!);
		await user.click(save);
		expect(ondecide).toHaveBeenCalledExactlyOnceWith({
			kind: 'invoice_number',
			value: '4711',
			action: 'correct',
			new_value: '4711 2',
			at_contact: true
		});
	});

	it('offers to reject what a source found, not what only a person added', () => {
		const offered = (given: KeptFact) => {
			const view = render(FactDecide, {
				props: { fact: given, ondecide: vi.fn(), oncancel: vi.fn() }
			});
			const reject = screen.queryAllByRole('button', { name: m.facts_decide_reject() });
			view.unmount();
			return reject.length;
		};
		expect(offered(fact)).toBe(1);
		expect(offered({ ...fact, origins: ['person', 'pattern'], state: 'corrected' })).toBe(1);
		expect(offered({ ...fact, origins: ['person'], state: 'added' })).toBe(0);
	});

	it('asks before it removes a fact only a person added', async () => {
		const user = userEvent.setup();
		const ondecide = vi.fn();
		const added: KeptFact = { ...fact, origins: ['person'], state: 'added' };
		render(FactDecide, { props: { fact: added, ondecide, oncancel: vi.fn() } });
		await user.click(screen.getByRole('button', { name: m.facts_decide_remove() }));
		expect(ondecide).not.toHaveBeenCalled();
		const dialog = await screen.findByRole('alertdialog');
		expect(dialog.textContent).toContain(m.facts_remove_confirm());
		await user.click(within(dialog).getByRole('button', { name: m.facts_decide_remove() }));
		expect(ondecide).toHaveBeenCalledWith({
			kind: 'invoice_number',
			value: '4711',
			action: 'withdraw'
		});
	});
});
