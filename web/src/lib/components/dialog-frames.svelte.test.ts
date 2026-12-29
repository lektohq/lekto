import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet, flushSync } from 'svelte';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { ReasonError } from '#lib/errors.ts';
import { low, phone } from '#lib/phone.svelte.ts';
import { reasonText, type Reason } from '#lib/reasons.ts';
import { leave } from '#lib/testing/leaving.ts';
import { left } from '#lib/testing/layers.ts';
import CodeDialog from './CodeDialog.svelte';
import EditorShell from './EditorShell.svelte';
import FormDialog from './FormDialog.svelte';
import PasswordDialog from './PasswordDialog.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

// What the frames of a dialog with a form do alike, and where each has its own way: which
// buttons stand there and in which order, what deleting asks and does, when closing asks, and
// where the focus goes; on a phone and wider.
const children = createRawSnippet(() => ({ render: () => `<input aria-label="Name" />` }));

const LIST = new URL('http://lekto/ui/documents');
const DELETE = 'Delete the space “Haushalt”';
const deleting = {
	ondelete: () => Promise.resolve(),
	deleteTitle: DELETE,
	deleteDescription: 'Only an empty space can be deleted.'
};
const form = { title: 'Space', submitLabel: 'Create', action: () => Promise.resolve(), children };

interface Frame {
	name: string;
	frame: typeof FormDialog | typeof EditorShell;
	/** What it needs to show, with deleting. */
	given: Record<string, unknown>;
	/** The word of its delete button beside the others and of the question. */
	word: string;
	/** Whether it closes itself once it deleted; else who uses it does. */
	closes: boolean;
}

const FRAMES: Frame[] = [
	{
		name: 'FormDialog',
		frame: FormDialog,
		given: { ...form, ...deleting },
		word: m.delete_title(),
		closes: true
	},
	{
		name: 'EditorShell',
		frame: EditorShell,
		given: { ...form, ...deleting },
		word: m.delete_title(),
		closes: false
	},
	{
		name: 'EditorShell that saves nothing itself',
		frame: EditorShell,
		given: { title: 'Token', children, ...deleting, deleteLabel: 'Revoke' },
		word: 'Revoke',
		closes: false
	}
];
const FORMS = FRAMES.filter(({ given }) => given.action);
const SIZES = [
	['wider', false],
	['on a phone', true]
] as const;
/** Each of `frames` at each size: its name, where, the frame and whether that is a phone. */
const each = (frames: Frame[]) =>
	frames.flatMap((frame) =>
		SIZES.map(([where, small]) => [frame.name, where, frame, small] as const)
	);

function show(frame: Frame['frame'], given: Record<string, unknown>) {
	const props = $state({ open: true, ...given });
	render(frame as never, props as never);
	return props;
}

/** The buttons of the dialog in the order they stand: what is written on each, and the name a
 * screen reader says where that is another. */
const buttons = () =>
	within(screen.getByRole('dialog'))
		.getAllByRole('button')
		.map((button) => {
			const text = button.textContent.trim();
			const label = button.getAttribute('aria-label');
			return label ? `${text} (${label})` : text;
		});

const question = () => screen.findByRole('alertdialog');
const unsaved = () => screen.queryByRole('alertdialog', { name: m.unsaved_title() });
const press = (name: string) => screen.getByRole('button', { name });

afterEach(() => {
	phone.override(null);
	low.override(null);
});

describe('the buttons of a dialog', () => {
	const alternative = { label: 'Reject', action: () => Promise.resolve() };
	const back = () => {};

	it.each([
		[
			'FormDialog',
			FormDialog,
			{ ...form, ...deleting, alternative },
			false,
			['Reject', `${m.delete_title()} (${DELETE})`, m.cancel(), 'Create', m.close()]
		],
		[
			'FormDialog on a phone',
			FormDialog,
			{ ...form, ...deleting, alternative },
			true,
			[m.cancel(), 'Create', 'Reject', DELETE]
		],
		[
			'EditorShell',
			EditorShell,
			{ ...form, ...deleting, back },
			false,
			[m.editor_back(), `${m.delete_title()} (${DELETE})`, m.cancel(), 'Create', m.close()]
		],
		[
			'EditorShell on a phone',
			EditorShell,
			{ ...form, ...deleting },
			true,
			[m.cancel(), 'Create', DELETE]
		],
		[
			'EditorShell on a phone, a later step',
			EditorShell,
			{ ...form, back, shortSubmitLabel: 'On' },
			true,
			[m.editor_back(), 'On']
		],
		[
			'EditorShell that saves nothing itself',
			EditorShell,
			FRAMES[2].given,
			false,
			[`Revoke (${DELETE})`, m.picker_done(), m.close()]
		],
		[
			'EditorShell that saves nothing itself, on a phone',
			EditorShell,
			FRAMES[2].given,
			true,
			[m.picker_done(), DELETE]
		],
		['EditorShell that only shows', EditorShell, { title: 'Token', children }, false, [m.close()]]
	] as const)('%s', async (_name, frame, given, small, expected) => {
		phone.override(small);
		show(frame, given);
		await screen.findByRole('dialog');
		expect(buttons()).toEqual(expected);
	});

	it.each(each(FORMS))(
		'%s, %s: Ctrl+Enter presses the submit',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			const user = userEvent.setup();
			const action = vi.fn(() => Promise.resolve());
			const props = show(frame, { ...given, action });
			await user.click(await screen.findByLabelText('Name'));
			await user.keyboard('{Control>}{Enter}{/Control}');
			await waitFor(() => expect(props.open).toBe(false));
			expect(action).toHaveBeenCalledOnce();
		}
	);
});

describe('an editor', () => {
	it('starts each of its parts at the top', async () => {
		const tabs = [
			{ value: 'one', label: 'One' },
			{ value: 'two', label: 'Two' }
		];
		const props = show(EditorShell, { ...form, tabs, tab: 'one' }) as { tab?: string };
		await screen.findByRole('dialog');
		const body = screen.getByRole('textbox', { name: 'Name' }).closest('.overflow-y-auto')!;
		body.scrollTop = 120;
		props.tab = 'two';
		flushSync();
		expect(body.scrollTop).toBe(0);
	});

	it.each(SIZES)('holds its action while it cannot save yet, %s', async (_, small) => {
		phone.override(small);
		show(EditorShell, { ...form, disabled: true });
		await screen.findByRole('dialog');
		expect(press('Create')).toHaveProperty('disabled', true);
	});

	it.each(SIZES)('leads back to the step before, not out, %s', async (_, small) => {
		phone.override(small);
		const back = vi.fn();
		show(EditorShell, { ...form, back });
		await screen.findByRole('dialog');
		await userEvent.click(press(m.editor_back()));
		expect(back).toHaveBeenCalledOnce();
		expect(screen.getByRole('dialog')).toBeTruthy();
	});
});

describe('the frame in a low window (a phone held sideways)', () => {
	const back = () => {};

	it.each(FRAMES)('$name: is that of a phone', async ({ frame, given }) => {
		const all = { ...given, back, description: 'What it is' };
		phone.override(true);
		show(frame, all);
		await screen.findByRole('dialog');
		const upright = [buttons(), screen.getByRole('dialog').className];
		cleanup();
		phone.override(false);
		low.override(true);
		show(frame, all);
		const dialog = await screen.findByRole('dialog');
		expect([buttons(), dialog.className]).toEqual(upright);
		// The whole screen also where the window is as wide as a desktop's.
		const from = (start: string) =>
			dialog.className.split(' ').filter((is) => is.startsWith(start));
		expect(from('sm:top-')).toEqual(['sm:top-0']);
		expect(from('sm:max-h-')).toEqual(['sm:max-h-dvh']);
		expect(from('sm:max-w-')).toEqual(['sm:max-w-none']);
	});

	it.each(FORMS)('$name: says why its action failed as on a phone', async ({ frame, given }) => {
		const action = () => Promise.reject(new ReasonError({ code: 'input_missing', params: {} }));
		const failed = async () => {
			show(frame, { ...given, action });
			await screen.findByRole('dialog');
			await userEvent.setup().click(press('Create'));
			return (await screen.findByRole('alert')).className;
		};
		phone.override(true);
		const upright = await failed();
		cleanup();
		phone.override(false);
		low.override(true);
		expect(await failed()).toBe(upright);
	});

	it.each(FRAMES)(
		'$name: keeps the field, the focus and what is typed as the window turns',
		async ({ frame, given }) => {
			phone.override(false);
			show(frame, given);
			const field = await screen.findByLabelText<HTMLInputElement>('Name');
			await userEvent.setup().type(field, 'Haushalt');
			for (const [narrow, flat] of [
				[false, true],
				[true, false],
				[false, false]
			]) {
				phone.override(narrow);
				low.override(flat);
				flushSync();
				expect(screen.queryByRole('button', { name: m.close() })).toEqual(
					narrow || flat ? null : expect.anything()
				);
				expect(screen.getByLabelText('Name')).toBe(field);
				expect(document.activeElement).toBe(field);
				expect(field.value).toBe('Haushalt');
			}
		}
	);
});

describe('the word on the button of a dialog', () => {
	// The dialogs that ask for the password or a code hand it on to theirs.
	const asking = { title: 'Codes', description: 'Confirm it.', onsubmit: () => Promise.resolve() };
	const all: [string, Frame['frame'] | typeof PasswordDialog, Record<string, unknown>][] = [
		...FORMS.map(({ name, frame, given }): (typeof all)[number] => [name, frame, given]),
		['PasswordDialog', PasswordDialog, asking],
		['CodeDialog', CodeDialog, asking]
	];
	it.each(all.flatMap((each) => SIZES.map((size) => [...each, ...size] as const)))(
		'%s: the short one stands only in the bar of a phone (%#)',
		async (_name, frame, given, _where, small) => {
			phone.override(small);
			const labels = { submitLabel: 'Generate new codes', shortSubmitLabel: 'Generate' };
			show(frame as Frame['frame'], { ...given, ...labels });
			await screen.findByRole('dialog');
			const submit = document.querySelector('button[type="submit"]');
			expect(submit?.textContent?.trim()).toBe(small ? 'Generate' : 'Generate new codes');
		}
	);
});

describe('why the action of a dialog failed', () => {
	it.each(each(FORMS))(
		'%s, %s: stands beside the button that ran it and does not scroll away',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			const reason: Reason = { code: 'input_missing', params: {} };
			show(frame, { ...given, action: () => Promise.reject(new ReasonError(reason)) });
			await screen.findByRole('dialog');
			// The bar of a phone names an editor's button by a short verb.
			const submit = document.querySelector<HTMLButtonElement>('button[type="submit"]')!;
			await userEvent.setup().click(submit);
			const alert = await screen.findByRole('alert');
			expect(alert.textContent?.trim()).toBe(reasonText(reason));
			expect(alert.closest('.overflow-y-auto')).toBeNull();
			const beside = small ? alert.previousElementSibling : alert.nextElementSibling;
			expect(beside?.contains(submit)).toBe(true);
		}
	);
});

describe('deleting in a dialog', () => {
	it.each(each(FRAMES))(
		'%s, %s: asks first',
		async (_name, _where, { frame, given, word }, small) => {
			phone.override(small);
			const user = userEvent.setup();
			const ondelete = vi.fn(() => Promise.resolve());
			const props = show(frame, { ...given, ondelete });
			await screen.findByRole('dialog');
			await user.click(press(DELETE));
			const asked = await question();
			expect(within(asked).getByRole('heading', { name: DELETE })).toBeTruthy();
			expect(asked.textContent).toContain(deleting.deleteDescription);
			expect(
				within(asked)
					.getAllByRole('button')
					.map((button) => button.textContent.trim())
			).toEqual([m.cancel(), word]);
			await user.click(within(asked).getByRole('button', { name: m.cancel() }));
			await left('alertdialog');
			expect(ondelete).not.toHaveBeenCalled();
			expect(props.open).toBe(true);
			// Back where the person was.
			await waitFor(() => expect(document.activeElement).toBe(press(DELETE)));
		}
	);

	it.each(each(FRAMES))(
		'%s, %s: once deleted it closes itself, or leaves that to who uses it',
		async (_name, _where, { frame, given, word, closes }, small) => {
			phone.override(small);
			const user = userEvent.setup();
			let finish!: () => void;
			const ondelete = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
			const props = show(frame, { ...given, ondelete });
			await screen.findByRole('dialog');
			await user.click(press(DELETE));
			await user.click(within(await question()).getByRole('button', { name: word }));
			expect(ondelete).toHaveBeenCalledOnce();
			// Until it is done, both stand.
			expect(screen.getByRole('alertdialog')).toBeTruthy();
			expect(props.open).toBe(true);
			finish();
			await left('alertdialog');
			expect(props.open).toBe(!closes);
		}
	);

	it.each(each(FORMS))(
		'%s, %s: is held while the dialog saves',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			let fail: (error: unknown) => void = () => {};
			show(frame, { ...given, action: () => new Promise((_, reject) => (fail = reject)) });
			const button = () => screen.getByRole<HTMLButtonElement>('button', { name: DELETE });
			expect(button().disabled).toBe(false);
			await userEvent.click(screen.getByRole('button', { name: 'Create' }));
			expect(button().disabled).toBe(true);
			fail(new ReasonError({ code: 'input_missing', params: {} }));
			await waitFor(() => expect(button().disabled).toBe(false));
		}
	);

	it.each(each(FRAMES))(
		'%s, %s: refused, the question stays with the reason as a toast',
		async (_name, _where, { frame, given, word }, small) => {
			phone.override(small);
			const said = vi.spyOn(toast, 'error');
			const user = userEvent.setup();
			const props = show(frame, { ...given, ondelete: () => Promise.reject(new Error('in use')) });
			await screen.findByRole('dialog');
			await user.click(press(DELETE));
			await user.click(within(await question()).getByRole('button', { name: word }));
			await waitFor(() => expect(said).toHaveBeenCalledOnce());
			expect(screen.getByRole('alertdialog')).toBeTruthy();
			expect(props.open).toBe(true);
		}
	);
});

describe('closing a dialog with a form', () => {
	async function typed(frame: Frame['frame'], given: Record<string, unknown>) {
		const user = userEvent.setup();
		const props = show(frame, given);
		await user.type(await screen.findByLabelText('Name'), 'Haushalt');
		return { user, props };
	}

	it.each(each(FORMS))(
		'%s, %s: Escape asks over what was typed; kept, the focus is back in the field',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			const { user, props } = await typed(frame, given);
			await user.keyboard('{Escape}');
			const asked = await question();
			expect(within(asked).getByRole('heading', { name: m.unsaved_title() })).toBeTruthy();
			expect(asked.textContent).toContain(m.unsaved_hint());
			await user.click(within(asked).getByRole('button', { name: m.cancel() }));
			await waitFor(() => expect(unsaved()).toBeNull());
			expect(props.open).toBe(true);
			await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('Name')));
			await user.keyboard('{Escape}');
			await user.click(within(await question()).getByRole('button', { name: m.unsaved_discard() }));
			await waitFor(() => expect(props.open).toBe(false));
			await waitFor(() => expect(unsaved()).toBeNull());
		}
	);

	it.each(FORMS)('$name: its X asks too', async ({ frame, given }) => {
		const { user, props } = await typed(frame, given);
		await user.click(press(m.close()));
		expect(await screen.findByRole('alertdialog', { name: m.unsaved_title() })).toBeTruthy();
		expect(props.open).toBe(true);
	});

	it.each(FORMS)(
		'$name: leaving the page asks over what was typed, and closes it with nothing typed',
		async ({ frame, given }) => {
			const { props } = await typed(frame, given);
			expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(true);
			expect(await screen.findByRole('alertdialog', { name: m.unsaved_title() })).toBeTruthy();
			expect(props.open).toBe(true);
			cleanup();

			const clean = show(frame, given);
			await screen.findByLabelText('Name');
			expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(false);
			expect(clean.open).toBe(false);
		}
	);

	it.each(FORMS)(
		'$name: leaving the page while its action runs asks nothing, and it stays until that ends',
		async ({ frame, given }) => {
			let done!: () => void;
			const action = () => new Promise<void>((resolve) => (done = resolve));
			const { user, props } = await typed(frame, { ...given, action });
			await user.click(press('Create'));
			expect(leave(LIST, { type: 'popstate', delta: -1 })).toBe(false);
			expect(props.open).toBe(true);
			done();
			await waitFor(() => expect(props.open).toBe(false));
			// Closed: what was typed is nothing to ask about.
			expect(leave(LIST)).toBe(false);
		}
	);

	it.each(FORMS)(
		'$name: the question before deleting goes with the page',
		async ({ frame, given }) => {
			const user = userEvent.setup();
			const props = show(frame, given);
			await user.click(press(DELETE));
			await question();
			leave(LIST);
			expect(props.open).toBe(false);
			await left('alertdialog');
		}
	);

	it.each(each(FORMS))(
		'%s, %s: "Abbrechen" closes it at once',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			const { user, props } = await typed(frame, given);
			await user.click(press(m.cancel()));
			await waitFor(() => expect(props.open).toBe(false));
			expect(unsaved()).toBeNull();
		}
	);

	it.each(each(FORMS))(
		'%s, %s: with nothing typed Escape closes it, and the focus goes back',
		async (_name, _where, { frame, given }, small) => {
			phone.override(small);
			const user = userEvent.setup();
			const opener = document.body.appendChild(document.createElement('button'));
			opener.focus();
			const props = show(frame, given);
			// The dialog takes the focus: its first field or button.
			await waitFor(() =>
				expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
			);
			await user.keyboard('{Escape}');
			await waitFor(() => expect(props.open).toBe(false));
			expect(unsaved()).toBeNull();
			await waitFor(() => expect(document.activeElement).toBe(opener));
			opener.remove();
		}
	);

	it.each(FORMS)(
		'$name: opened again, it says nothing of the last time',
		async ({ frame, given }) => {
			const action = () => Promise.reject(new Error('gone'));
			const { user, props } = await typed(frame, { ...given, action });
			await user.click(press('Create'));
			await screen.findByRole('alert');
			await user.click(press(m.cancel()));
			await left('dialog');
			props.open = true;
			await screen.findByRole('dialog');
			expect(screen.queryByRole('alert')).toBeNull();
			// Nor is what was typed then something to ask about now.
			await user.keyboard('{Escape}');
			await waitFor(() => expect(props.open).toBe(false));
			expect(unsaved()).toBeNull();
		}
	);

	it('goes by what an editor says of itself, not by what was typed (`dirty`)', async () => {
		const clean = await typed(EditorShell, { ...form, dirty: false });
		await clean.user.keyboard('{Escape}');
		await waitFor(() => expect(clean.props.open).toBe(false));
		expect(unsaved()).toBeNull();
		cleanup();

		const user = userEvent.setup();
		const held = show(EditorShell, { ...form, dirty: true });
		await screen.findByLabelText('Name');
		await user.keyboard('{Escape}');
		expect(await screen.findByRole('alertdialog', { name: m.unsaved_title() })).toBeTruthy();
		expect(held.open).toBe(true);
	});
});

describe('a second way to finish a dialog', () => {
	let user: ReturnType<typeof userEvent.setup>;
	beforeEach(() => (user = userEvent.setup()));

	const button = (name: string) => press(name) as HTMLButtonElement;

	it.each(SIZES)('%s: it closes the dialog once it is done', async (_where, small) => {
		phone.override(small);
		let finish!: () => void;
		const action = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
		const saved = vi.fn(() => Promise.resolve());
		const props = show(FormDialog, {
			...form,
			action: saved,
			alternative: { label: 'Reject', action }
		});
		await screen.findByRole('dialog');
		await user.click(button('Reject'));
		await user.click(button('Reject'));
		expect(action).toHaveBeenCalledOnce();
		// Held as while the dialog saves: not disabled, so it keeps the focus.
		for (const name of ['Reject', 'Create', m.cancel()]) {
			expect(button(name).getAttribute('aria-disabled'), name).toBe('true');
			expect(button(name).disabled, name).toBe(false);
		}
		expect(document.activeElement).toBe(button('Reject'));
		await user.click(button('Create'));
		expect(props.open).toBe(true);
		finish();
		await waitFor(() => expect(props.open).toBe(false));
		expect(saved).not.toHaveBeenCalled();
	});

	it.each(SIZES)('%s: nothing closes the dialog while it runs', async (_where, small) => {
		phone.override(small);
		const alternative = { label: 'Reject', action: () => new Promise<void>(() => {}) };
		const props = show(FormDialog, { ...form, alternative });
		await screen.findByRole('dialog');
		await user.click(button('Reject'));
		await user.click(button(m.cancel()));
		if (!small) await user.click(button(m.close()));
		await user.keyboard('{Escape}');
		expect(props.open).toBe(true);
	});

	it.each(SIZES)('%s: only why the last one failed is said', async (_where, small) => {
		phone.override(small);
		const [missing, unknown] = ['input_missing', 'input_unknown'].map(
			(code) => ({ code, params: {} }) as Reason
		);
		const refused = (reason: Reason) => () => Promise.reject(new ReasonError(reason));
		show(FormDialog, {
			...form,
			action: refused(missing),
			alternative: { label: 'Reject', action: refused(unknown) }
		});
		const said = () => screen.queryAllByRole('alert').map((alert) => alert.textContent?.trim());
		await screen.findByRole('dialog');
		for (const [name, reason] of [
			['Create', missing],
			['Reject', unknown],
			['Create', missing]
		] as const) {
			await user.click(button(name));
			await waitFor(() => expect(said()).toEqual([reasonText(reason)]));
		}
	});

	it.each(SIZES)('%s: refused, it says why and can be tried again', async (_where, small) => {
		phone.override(small);
		let answer: () => Promise<void> = () => Promise.reject(new Error('gone'));
		const props = show(FormDialog, {
			...form,
			alternative: { label: 'Reject', action: () => answer() }
		});
		await screen.findByRole('dialog');
		await user.click(button('Reject'));
		const alert = await screen.findByRole('alert');
		expect(alert.textContent.trim()).not.toBe('');
		expect(props.open).toBe(true);
		expect(button('Reject').disabled).toBe(false);
		// Tried again it says nothing until it has an answer.
		answer = () => new Promise<void>(() => {});
		await user.click(button('Reject'));
		await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
	});

	it('starts anew when the dialog opens again', async () => {
		const alternative = { label: 'Reject', action: () => Promise.reject(new Error('gone')) };
		const props = show(FormDialog, { ...form, alternative });
		await screen.findByRole('dialog');
		await user.click(button('Reject'));
		await screen.findByRole('alert');
		await user.click(button(m.cancel()));
		await left('dialog');
		props.open = true;
		await screen.findByRole('dialog');
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('is held while the dialog saves', async () => {
		const rejected = vi.fn(() => Promise.resolve());
		show(FormDialog, {
			...form,
			action: () => new Promise<void>(() => {}),
			alternative: { label: 'Reject', action: rejected }
		});
		await screen.findByRole('dialog');
		await user.click(button('Create'));
		expect(button('Reject').getAttribute('aria-disabled')).toBe('true');
		await user.click(button('Reject'));
		expect(rejected).not.toHaveBeenCalled();
	});
});
