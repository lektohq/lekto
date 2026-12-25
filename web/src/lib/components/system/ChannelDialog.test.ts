// What the dialog of a mailbox and the dialog of an intake folder do the same way: the footer, the
// test of the connection or the check of the paths, and what happens when the dialog is shown
// another object.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import {
	fakeApi,
	inTurn,
	noContent,
	problem,
	recording,
	type Routes,
	type Sent,
	held
} from '#lib/testing/api.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { optionsOf } from '#lib/testing/select.ts';
import { signIn } from '#lib/testing/session.ts';
import { folderOf, mailboxOf } from '#lib/testing/system.ts';
import { settled } from '#lib/testing/time.ts';
import FolderDialog from './FolderDialog.svelte';
import MailboxDialog from './MailboxDialog.svelte';

interface Handlers {
	onsaved: () => void;
	ondeleted: () => void;
}

/** A dialog on screen. */
interface Shown {
	/** The same object once more, as a new object (the page read it anew). */
	again: () => Promise<void>;
	/** Another object, of the given name. */
	another: (name: string) => Promise<void>;
}

interface Channel {
	name: string;
	/** The path of the objects of the channel in the API. */
	api: string;
	/** What the dialog sends its connection or its paths to. */
	testPath: string;
	/** What the API answers to it. */
	found: unknown;
	/** What the dialog asks the next run of a stored object with, below its path. */
	run: string;
	runButton: () => string;
	/** What it says once the run is asked for. */
	queuedText: () => string;
	/** The routes the dialog loads its choices from, besides the people. */
	choices: Routes;
	/** The stored object the dialogs show, with its id and its name. */
	object: { id: string; name: string };
	id: string;
	stored: string;
	/** Shows the dialog of the stored object. */
	show: (handlers: Handlers) => Shown;
	testButton: () => string;
	/** The line the answer of the test brings. */
	foundText: () => string;
	/** The line while the test runs. */
	busyText: () => string;
	/** The field the test asks with, that forgets the answer when typed in. */
	askingField: () => string;
	/** A field of the channel besides the name, with what it holds at the start. */
	own: { label: () => string; initial: string };
	/** The title of the button in the footer that deletes the stored object. */
	deleteTitle: () => string;
	/** The button of the part that holds the people to choose from. */
	peoplePart: () => string;
	/** A text of that part. */
	peoplePartText: () => string;
}

const MAILBOX = mailboxOf();
const FOLDER = folderOf({ name: 'Scanner' });

const noHandlers = (): Handlers => ({ onsaved: vi.fn(), ondeleted: vi.fn() });

const CHANNELS: Channel[] = [
	{
		name: 'mailbox',
		api: '/api/v1/mailboxes',
		testPath: '/api/v1/mailboxes/test',
		found: {
			ok: true,
			folders: ['INBOX', 'Archiv'],
			keywords: [],
			own_keywords: true,
			error: null
		},
		run: 'fetch',
		runButton: () => m.mailbox_fetch(),
		queuedText: () => m.mailbox_fetch_queued(),
		choices: { 'GET /api/v1/document-types': () => [] },
		object: MAILBOX,
		id: MAILBOX.id,
		stored: MAILBOX.name,
		show: (handlers) => {
			const view = render(MailboxDialog, { open: true, mailbox: MAILBOX, ...handlers });
			return {
				again: () => view.rerender({ mailbox: { ...MAILBOX } }),
				another: (name) => view.rerender({ mailbox: { ...MAILBOX, id: 'another', name } })
			};
		},
		testButton: () => m.mail_test(),
		foundText: () => m.mail_test_ok({ count: 2 }),
		busyText: () => m.mail_testing(),
		askingField: () => m.mail_host(),
		own: { label: () => m.mail_password(), initial: '' },
		deleteTitle: () => m.mailbox_delete_title({ name: MAILBOX.name }),
		peoplePart: () => m.mailbox_part_fetch(),
		peoplePartText: () => m.mail_folders()
	},
	{
		name: 'folder',
		api: '/api/v1/intake-folders',
		testPath: '/api/v1/intake-folders/check',
		found: [
			{
				role: 'folder',
				path: '/inbox',
				exists: true,
				readable: true,
				writable: true,
				files: 3,
				folders: 1
			},
			{
				role: 'failed_to',
				path: '/inbox/failed',
				exists: false,
				readable: false,
				writable: false,
				files: 0,
				folders: 0
			}
		],
		run: 'scan',
		runButton: () => m.folder_scan(),
		queuedText: () => m.folder_scan_queued(),
		choices: {},
		object: FOLDER,
		id: FOLDER.id,
		stored: FOLDER.name,
		show: (handlers) => {
			const view = render(FolderDialog, { open: true, folder: FOLDER, ...handlers });
			return {
				again: () => view.rerender({ folder: { ...FOLDER } }),
				another: (name) => view.rerender({ folder: { ...FOLDER, id: 'another', name } })
			};
		},
		testButton: () => m.folder_check(),
		foundText: () => m.folder_check_made_later(),
		busyText: () => m.folder_checking(),
		askingField: () => m.folder_path(),
		own: { label: () => m.folder_path(), initial: FOLDER.path },
		deleteTitle: () => m.folder_delete_title({ name: FOLDER.name }),
		peoplePart: () => m.folder_part_reading(),
		peoplePartText: () => m.mail_interval()
	}
];

const PEOPLE = [
	{ id: 'erika', username: 'erika', display_name: 'Erika', active: true },
	{ id: 'max', username: 'max', display_name: 'Max', active: true }
];

const sent: Sent[] = [];
/** Whether the people cannot be loaded. */
let peopleFail = false;

/** The API of a channel; what is given answers instead of what the channel serves. */
function serve(channel: Channel, instead: Routes = {}) {
	const id = channel.id;
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'GET /api/v1/users': () =>
						peopleFail ? problem(500, { detail: 'an unexpected error occurred' }) : PEOPLE,
					...channel.choices,
					[`POST ${channel.testPath}`]: () => channel.found,
					[`POST ${channel.api}`]: () => channel.object,
					[`PATCH ${channel.api}/${id}`]: () => channel.object,
					[`DELETE ${channel.api}/${id}`]: () => noContent(),
					[`POST ${channel.api}/${id}/${channel.run}`]: () => null,
					...instead
				},
				sent
			)
		)
	);
}

beforeEach(() => {
	signIn('admin', { id: 'erika', username: 'erika' });
	sent.length = 0;
	peopleFail = false;
});

afterEach(() => {
	session.clear();
});

describe.each(CHANNELS)('the dialog of a $name', (channel) => {
	const testButton = () =>
		screen.getByRole('button', { name: channel.testButton() }) as HTMLButtonElement;
	const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;

	beforeEach(() => serve(channel));

	it('saves a stored one as a change of it, and says it was saved', async () => {
		const user = userEvent.setup();
		const handlers = noHandlers();
		channel.show(handlers);
		await user.click(await screen.findByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(handlers.onsaved).toHaveBeenCalledOnce());
		expect(handlers.ondeleted).not.toHaveBeenCalled();
		const calls = sent.map((call) => `${call.method} ${call.path}`);
		expect(calls).toContain(`PATCH ${channel.api}/${channel.id}`);
		expect(calls).not.toContain(`POST ${channel.api}`);
	});

	it('asks for the next run of a stored one at once, and says so', async () => {
		const user = userEvent.setup();
		const said = vi.spyOn(toast, 'success');
		channel.show(noHandlers());
		await user.click(await screen.findByRole('button', { name: channel.runButton() }));
		await vi.waitFor(() => expect(said).toHaveBeenCalledWith(channel.queuedText()));
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			`POST ${channel.api}/${channel.id}/${channel.run}`
		);
	});

	it('holds the run button while it asks for the run, and frees it once it has', async () => {
		const user = userEvent.setup();
		const said = vi.spyOn(toast, 'success');
		const asking = held();
		serve(channel, { [`POST ${channel.api}/${channel.id}/${channel.run}`]: asking.route });
		channel.show(noHandlers());
		const button = await screen.findByRole('button', { name: channel.runButton() });
		await user.click(button);
		expect(isOff(button)).toBe(true);
		expect(document.activeElement).toBe(button);
		await user.click(button);
		expect(asking.asked).toBe(1);
		asking.answer(null);
		await waitFor(() => expect(said).toHaveBeenCalledWith(channel.queuedText()));
		await waitFor(() => expect(isOff(button)).toBe(false));
	});

	it('says why the next run could not be asked for, and can be asked again', async () => {
		const user = userEvent.setup();
		const refused = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		serve(channel, {
			[`POST ${channel.api}/${channel.id}/${channel.run}`]: inTurn(
				() => problem(500, { detail: 'boom' }),
				() => null
			)
		});
		channel.show(noHandlers());
		const button = await screen.findByRole('button', { name: channel.runButton() });
		await user.click(button);
		await vi.waitFor(() => expect(refused).toHaveBeenCalledExactlyOnceWith('boom'));
		expect(said).not.toHaveBeenCalled();
		await user.click(button);
		await vi.waitFor(() => expect(said).toHaveBeenCalledExactlyOnceWith(channel.queuedText()));
	});

	it('says why its test failed, and shows what the next one finds instead', async () => {
		const user = userEvent.setup();
		serve(channel, {
			[`POST ${channel.testPath}`]: inTurn(
				() => problem(500, { detail: 'boom' }),
				() => channel.found
			)
		});
		channel.show(noHandlers());
		await screen.findByLabelText(channel.askingField());
		await user.click(testButton());
		expect(await screen.findByText('boom')).toBeTruthy();
		expect(screen.queryByText(channel.foundText())).toBeNull();
		await user.click(testButton());
		expect(await screen.findByText(channel.foundText())).toBeTruthy();
		expect(screen.queryByText('boom')).toBeNull();
	});

	it('closes when deleted from its footer', async () => {
		const user = userEvent.setup();
		channel.show(noHandlers());
		await user.click(await screen.findByRole('button', { name: channel.deleteTitle() }));
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('says it was deleted, not saved, when deleted from its footer', async () => {
		const user = userEvent.setup();
		const handlers = noHandlers();
		channel.show(handlers);
		await user.click(await screen.findByRole('button', { name: channel.deleteTitle() }));
		const ask = await screen.findByRole('alertdialog');
		await user.click(within(ask).getByRole('button', { name: m.delete_title() }));
		await vi.waitFor(() => expect(handlers.ondeleted).toHaveBeenCalledExactlyOnceWith(channel.id));
		expect(handlers.onsaved).not.toHaveBeenCalled();
		expect(sent.map((call) => `${call.method} ${call.path}`)).toContain(
			`DELETE ${channel.api}/${channel.id}`
		);
	});

	it('drops the answer of a test the form left behind', async () => {
		const user = userEvent.setup();
		const test = held();
		serve(channel, {
			[`POST ${channel.testPath}`]: test.route
		});
		channel.show(noHandlers());
		const asking = await screen.findByLabelText(channel.askingField());
		await user.click(testButton());
		expect(isOff(testButton())).toBe(true);
		await user.type(asking, 'x'); // what it asks with changes while the test runs
		test.answer(channel.found);
		await settled();
		expect(screen.queryByText(channel.foundText())).toBeNull();
		expect(screen.queryByText(channel.busyText())).toBeNull();
		expect(isOff(testButton())).toBe(false);
	});

	it('keeps what is typed when the page reads the same object anew', async () => {
		const user = userEvent.setup();
		const shown = channel.show(noHandlers());
		const name = (await screen.findByLabelText(m.field_name())) as HTMLInputElement;
		await user.clear(name);
		await user.type(name, 'Neuer Name');
		await user.type(field(channel.own.label()), 'x');
		const loads = () => sent.filter((call) => call.path === '/api/v1/users').length;
		const before = loads();

		// After a fetch, a run or a reconnect of the event stream: the same object, a new one.
		await shown.again();

		expect(field(m.field_name()).value).toBe('Neuer Name');
		expect(field(channel.own.label()).value).toBe(`${channel.own.initial}x`);
		// And its choices are not loaded once more.
		expect(loads()).toBe(before);
	});

	it('starts anew for another object', async () => {
		const user = userEvent.setup();
		const shown = channel.show(noHandlers());
		expect(((await screen.findByLabelText(m.field_name())) as HTMLInputElement).value).toBe(
			channel.stored
		);
		await user.type(field(channel.own.label()), 'x');
		await shown.another('Zweites');
		await vi.waitFor(() => expect(field(m.field_name()).value).toBe('Zweites'));
		expect(field(channel.own.label()).value).toBe(channel.own.initial);
	});

	it('forgets what the test found when the dialog opens for another object', async () => {
		const user = userEvent.setup();
		const shown = channel.show(noHandlers());
		await screen.findByLabelText(channel.askingField());
		await user.click(testButton());
		expect(await screen.findByText(channel.foundText())).toBeTruthy();
		await shown.another('Zweites');
		await settled();
		expect(screen.queryByText(channel.foundText())).toBeNull();
	});

	it('shows when the people cannot be loaded, with a retry', async () => {
		const user = userEvent.setup();
		peopleFail = true;
		channel.show(noHandlers());
		const failure = await screen.findByRole('alert');
		expect(failure.textContent).toContain(m.retry());
		// In the part that chooses the people: hidden while the first part shows, there once its
		// button is pressed.
		expect(failure.closest('.hidden')).not.toBeNull();
		await user.click(screen.getByText(channel.peoplePart()).closest('button')!);
		expect(failure.closest('.hidden')).toBeNull();
		expect(failure.parentElement!.textContent).toContain(channel.peoplePartText());
		peopleFail = false;
		await user.click(screen.getByRole('button', { name: m.retry() }));
		await vi.waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
		expect(sent.filter((call) => call.path === '/api/v1/users')).toHaveLength(2);
	});

	describe('to who manages the intake and is no admin', () => {
		beforeEach(() => {
			signIn('user', { id: 'erika', username: 'erika', roles: ['manage:intake'] });
		});

		it('offers anyone as the fallback', async () => {
			channel.show(noHandlers());
			const fallback = (await screen.findByLabelText(m.mail_fallback())) as HTMLButtonElement;
			expect(fallback.disabled).toBe(false);
			await settled();
			expect((await optionsOf(fallback)).map((option) => option.value)).toEqual([
				'nothing',
				'erika',
				'max'
			]);
		});
	});
});
