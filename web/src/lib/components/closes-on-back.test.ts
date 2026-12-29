import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { arrived, entryNumber, openPage, pressBack } from '#lib/testing/back.ts';
import { left, openMenu } from '#lib/testing/layers.ts';
import ConfirmDialog from './ConfirmDialog.svelte';
import EditorShell from './EditorShell.svelte';
import FormDialog from './FormDialog.svelte';
import InfoTip from './InfoTip.svelte';
import PhoneSheet from './PhoneSheet.svelte';
import SearchSelect from './SearchSelect.svelte';
import Select from './Select.svelte';
import SortMenu from './SortMenu.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
// The real picker, not the stand-in of the other component tests (`tests/setup.ts`).
vi.unmock('#lib/components/DateInput.svelte');
const { default: DateInput } = await import('./DateInput.svelte');

const text = createRawSnippet(() => ({ render: () => '<p>Text</p>' }));
const options = [
	{ value: 'a', label: 'Alpha' },
	{ value: 'b', label: 'Beta' }
];
const form = {
	open: true,
	title: 'Space',
	submitLabel: 'Create',
	action: () => Promise.resolve(),
	children: createRawSnippet(() => ({ render: () => '<input aria-label="Name" />' }))
};

/** The entry of the page shown, and the entries SvelteKit's router heard the browser arrive at. */
let here: number;
let heard: (number | undefined)[];

beforeEach(() => {
	openPage();
	here = openPage();
	heard = [];
	const router = () => heard.push(entryNumber());
	window.addEventListener('popstate', router);
	onTestFinished(() => window.removeEventListener('popstate', router));
});

/** What can stand over a page, by its root (`components/ui`, or the component that takes the
 * library's itself): its role, and how it opens; what opened it has the focus again after. */
interface Over {
	name: string;
	role: 'dialog' | 'alertdialog' | 'menu' | 'listbox';
	open: () => Promise<HTMLElement | void>;
}

const OVER: Over[] = [
	{
		name: 'Dialog',
		role: 'dialog',
		open: async () => {
			render(FormDialog, { ...form });
		}
	},
	{
		name: 'AlertDialog',
		role: 'alertdialog',
		open: async () => {
			render(ConfirmDialog, {
				open: true,
				title: 'Delete it?',
				description: 'It is gone then.',
				confirmLabel: 'Delete',
				onconfirm: () => Promise.resolve()
			});
		}
	},
	{
		name: 'Sheet',
		role: 'dialog',
		open: async () => {
			render(PhoneSheet, { open: true, title: 'Filters', close: text, children: text });
		}
	},
	{
		name: 'Popover',
		role: 'dialog',
		open: async () => {
			render(SearchSelect, { options, title: 'Choose', placeholder: 'none', value: 'a' });
			const trigger = screen.getByRole('combobox');
			await userEvent.click(trigger);
			return trigger;
		}
	},
	{
		name: 'DropdownMenu',
		role: 'menu',
		open: async () => {
			render(SortMenu, {
				options,
				value: 'a',
				short: { key: 'Alpha', direction: null },
				onchange: () => {}
			});
			const trigger = screen.getByRole('button');
			trigger.focus();
			await openMenu(trigger);
			return trigger;
		}
	},
	{
		name: 'Select',
		role: 'listbox',
		open: async () => {
			render(Select, { options, value: 'a', 'aria-label': 'Pick' });
			const trigger = screen.getByRole('combobox', { name: 'Pick' });
			trigger.focus();
			await fireEvent.pointerDown(trigger, { button: 0, pointerType: 'mouse' });
			return trigger;
		}
	},
	{
		name: 'DateInput',
		role: 'dialog',
		open: async () => {
			render(DateInput, { value: '2026-10-26', label: 'Document date' });
			const trigger = screen.getByRole('button');
			trigger.focus();
			await userEvent.click(trigger);
			return trigger;
		}
	},
	{
		name: 'InfoTip',
		role: 'dialog',
		open: async () => {
			render(InfoTip, { label: 'About it', children: text });
			const trigger = screen.getByRole('button', { name: 'About it' });
			trigger.focus();
			await userEvent.keyboard('{Enter}');
			return trigger;
		}
	}
];

describe('the back button', () => {
	it.each(OVER.map((over) => [over.name, over] as const))(
		'closes what stands over the page and leaves the page as it was: %s',
		async (_, { role, open }) => {
			const trigger = await open();
			await screen.findByRole(role, { hidden: true });
			await arrived();
			await pressBack();
			await left(role);
			expect(entryNumber()).toBe(here);
			expect(heard).toEqual([]);
			if (trigger) expect(document.activeElement).toBe(trigger);
			// Nothing is open any more: it leaves the page.
			await pressBack();
			expect(heard).toEqual([here - 1]);
		}
	);

	it('leaves the page under a hint the mouse only passes', async () => {
		const user = userEvent.setup();
		render(InfoTip, { label: 'About it', children: text });
		await user.pointer({ target: document.body, coords: { clientX: 200, clientY: 200 } });
		await user.hover(screen.getByRole('button', { name: 'About it' }));
		await screen.findByRole('dialog', { hidden: true });
		await pressBack();
		expect(heard).toEqual([here - 1]);
	});

	it('asks over what was typed; pressed again it closes the question, and nothing is lost', async () => {
		render(FormDialog, { ...form });
		const name = await screen.findByLabelText<HTMLInputElement>('Name');
		await userEvent.type(name, 'Typed');
		await pressBack();
		await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await pressBack();
		await left('alertdialog');
		expect(name.isConnected && name.value).toBe('Typed');
		await pressBack();
		await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await userEvent.click(screen.getByRole('button', { name: m.unsaved_discard() }));
		await left('dialog');
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
	});

	it('closes neither a dialog nor a question while its action runs', async () => {
		const answers = Promise.withResolvers<void>();
		render(FormDialog, { ...form, action: () => answers.promise });
		await userEvent.click(await screen.findByRole('button', { name: 'Create' }));
		await pressBack();
		expect(screen.getByRole('dialog').dataset.state).toBe('open');
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
		answers.resolve();
		await left('dialog');
	});

	it('leaves the entry a dialog stands in, unless something is unsaved or its action runs', async () => {
		const answers = Promise.withResolvers<void>();
		render(FormDialog, { ...form, inEntry: true, action: () => answers.promise });
		const name = await screen.findByLabelText('Name');
		// Without it in the entry before, the dialog closes there (`lib/history-state.ts`).
		await pressBack();
		expect(heard).toEqual([here - 1]);
		openPage();
		await userEvent.type(name, 'Typed');
		await pressBack();
		await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await pressBack();
		await left('alertdialog');
		await userEvent.click(screen.getByRole('button', { name: 'Create' }));
		await pressBack();
		expect(screen.getByRole('dialog').dataset.state).toBe('open');
		expect(heard).toEqual([here - 1]);
		answers.resolve();
		await left('dialog');
	});

	it('leads from a later step of an editor to the one before, but not while its action runs', async () => {
		const back = vi.fn();
		const answers = Promise.withResolvers<void>();
		const { rerender } = render(EditorShell, {
			...form,
			action: () => answers.promise,
			stay: true,
			back
		});
		await screen.findByRole('dialog');
		await pressBack();
		expect(back).toHaveBeenCalledOnce();
		await userEvent.click(screen.getByRole('button', { name: 'Create' }));
		await pressBack();
		expect(back).toHaveBeenCalledOnce();
		answers.resolve();
		await arrived();
		// The first step.
		await rerender({ back: undefined });
		await pressBack();
		await left('dialog');
		expect(back).toHaveBeenCalledOnce();
		expect(entryNumber()).toBe(here);
		expect(heard).toEqual([]);
	});
});
