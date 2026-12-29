// The layout rules of web/DESIGN.md in a browser, for every area from the narrowest width a page
// must reflow to up to a desktop's (`WIDTHS`): nothing scrolls sideways, no text sticks
// out of the box that holds it, no step of a run breaks its name letter by letter, every control
// is a finger's size on the phone (44 pixels, a larger invisible hit area counts) and at least 24
// pixels wider, no page logs an error, and none falls to the error page. Every area, with
// something in it: the spec creates what the pages show (a contact, a type with a title pattern
// and a field, a tag, a space, a rule, a webhook, a paused mailbox with a mail rule, a paused
// intake folder with a folder rule, all with a word in their names that is wider than a phone; a
// document, a document in the trash, a deleted user where the instance has none yet) and deletes it
// again, as far as the API lets it: a deleted user stays deleted, at most one per instance. The
// deleted users stand unfolded when measured, the trash also in its selection mode (`STATES`). And
// every frame a page opens, one of each: the navigation sheet and the filter sheet of the phone, a
// dialog, a form dialog, an editor, a question, a menu. In a window lower than the sidebar beside
// the documents, the sidebar scrolls and none of its parts is cut. On a phone held sideways the same
// frames, "Edit PDF" and a calendar: each within the window, with room for what scrolls in it and
// for a field beside the keyboard, no field in text iOS zooms into. Signs in as the admin of the
// environment, as `areas.spec.ts` does. CI runs it (`.github/workflows/ci.yml`, job `e2e`).
// `tests/layout-paths.test.ts` holds the pages and tabs it measures against those of the app.
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-e2e.md`.
import { expect, type Locator, type Page } from '@playwright/test';
import { seenArchived, signIn, test } from './fixtures.ts';
import { watch } from './watch.ts';

const NAME = `e2e-layout-${Date.now()}`;
/** A name with a word of 60 characters. */
const LONG = `${NAME} ${'Muster'.repeat(10)}`;

const PATHS = [
	'/ui/',
	'/ui/inbox',
	'/ui/inbox?tab=review',
	'/ui/documents',
	'/ui/documents/trash',
	'/ui/spaces',
	'/ui/rules',
	'/ui/rules/new',
	'/ui/rules?kind=mail',
	'/ui/rules/mail/new',
	'/ui/rules?kind=folder',
	'/ui/rules/folder/new',
	'/ui/webhooks',
	'/ui/webhooks/new',
	'/ui/system',
	'/ui/system?tab=classifier',
	'/ui/system?tab=search',
	'/ui/system?tab=automation',
	'/ui/system?tab=intake',
	'/ui/system?tab=configuration',
	'/ui/admin/master-data',
	'/ui/admin/master-data?tab=document-types',
	'/ui/admin/master-data?tab=tags',
	'/ui/admin/master-data?tab=fields',
	'/ui/admin/master-data?tab=identifiers',
	'/ui/admin/master-data?tab=proposals',
	'/ui/admin/users',
	'/ui/admin/users?tab=roles',
	'/ui/settings',
	'/ui/settings?tab=sign-in',
	'/ui/settings?tab=notifications',
	'/ui/settings?tab=tokens',
	'/ui/settings?tab=identifiers'
];

/** What a page folds away, unfolded before it is measured. */
const UNFOLD: Record<string, (page: Page) => Promise<void>> = {
	'/ui/admin/users': (page) => page.getByRole('button', { name: /^Deleted · / }).click()
};

/** A page measured once more in another state: its name, its path and how it gets there. */
const STATES: { name: string; path: string; enter: (page: Page) => Promise<void> }[] = [
	{
		name: '/ui/documents/trash (selection mode)',
		path: '/ui/documents/trash',
		enter: async (page) => {
			await page.getByRole('button', { name: 'Select', exact: true }).click();
			await page.getByRole('checkbox').first().waitFor();
		}
	}
];

/** The marker of the error page (`src/routes/+error.svelte`), whichever title it shows: a fault,
 * a missing page, no connection. */
const ERROR_PAGE = 'error-page';

const made = {
	contact: '',
	type: '',
	field: '',
	tag: '',
	space: '',
	rule: '',
	webhook: '',
	mailbox: '',
	mailRule: '',
	folder: '',
	folderRule: '',
	document: '',
	trashed: ''
};

/** The pages of what the spec made: lists show it, and each has a page of its own. */
function madePaths(): string[] {
	return [
		`/ui/documents?contact=${made.contact}`,
		// The year of the document, which shows its months.
		'/ui/documents?date_from=2026-01-01&date_to=2026-12-31',
		`/ui/documents/${made.document}`,
		`/ui/documents/${made.document}?tab=properties`,
		`/ui/documents/${made.document}?tab=processing`,
		`/ui/rules/${made.rule}`,
		`/ui/rules/${made.rule}/edit`,
		`/ui/rules/${made.rule}/apply`,
		`/ui/webhooks/${made.webhook}`,
		`/ui/webhooks/${made.webhook}/edit`,
		`/ui/system/mailboxes/${made.mailbox}`,
		`/ui/rules/mail/${made.mailRule}`,
		`/ui/rules/mail/${made.mailRule}/edit`,
		`/ui/rules/mail/${made.mailRule}/apply`,
		`/ui/system/folders/${made.folder}`,
		`/ui/rules/folder/${made.folderRule}`,
		`/ui/rules/folder/${made.folderRule}/edit`,
		`/ui/rules/folder/${made.folderRule}/apply`
	];
}

// The narrowest: 320 px, what a page must reflow to without scrolling sideways.
const WIDTHS = [
	{ name: 'narrow', width: 320, height: 640, target: 44, phone: true },
	{ name: 'phone', width: 390, height: 844, target: 44, phone: true },
	{ name: 'tablet', width: 768, height: 1024, target: 24, phone: false },
	{ name: 'laptop', width: 1024, height: 768, target: 24, phone: false },
	{ name: 'desktop', width: 1440, height: 900, target: 24, phone: false }
];

/** The names of the steps of a run that break so narrow that a line holds fewer than three
 * characters: a card that leaves its name a few pixels breaks it letter by letter. */
async function squeezed(page: Page) {
	return page.locator('html').evaluate(() => {
		const found: string[] = [];
		for (const name of document.querySelectorAll<HTMLElement>('[data-node] .font-semibold')) {
			const text = name.firstChild;
			if (!(text instanceof Text) || name.getClientRects().length === 0) continue;
			const lines = new Map<number, number>();
			for (let at = 0; at < text.length; at++) {
				if (/\s/.test(text.data[at])) continue;
				const range = document.createRange();
				range.setStart(text, at);
				range.setEnd(text, at + 1);
				const top = Math.round(range.getBoundingClientRect().top);
				lines.set(top, (lines.get(top) ?? 0) + 1);
			}
			if (lines.size > 1 && [...lines.values()].some((count) => count < 3)) {
				found.push(`the step "${text.data.trim()}" breaks letter by letter`);
			}
		}
		return found;
	});
}

/** The texts of `root` that stick out sideways of the box that holds them, also where a card
 * cuts them off and the page grows no wider, and those of which a box shows nothing. */
async function spilled(root: Locator) {
	return root.evaluate((root) => {
		const found = new Set<string>();
		const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		while (texts.nextNode()) {
			const text = texts.currentNode as Text;
			// The labels of a chart place themselves.
			if (!text.data.trim() || text.parentElement?.closest('svg, .sr-only')) continue;
			const range = document.createRange();
			range.selectNodeContents(text);
			let { left, right } = range.getBoundingClientRect();
			if (left === right) continue;
			for (let box = text.parentElement; box && box !== root; box = box.parentElement) {
				const { display, overflowX, position } = getComputedStyle(box);
				if (display === 'inline' || display === 'contents') continue;
				// A row that scrolls sideways may reach the edges of the screen.
				if (overflowX === 'auto' || overflowX === 'scroll') break;
				const edges = box.getBoundingClientRect();
				if (overflowX !== 'visible') {
					left = Math.max(left, edges.left);
					right = Math.min(right, edges.right);
					if (right <= left) {
						found.add(`"${text.data.trim().slice(0, 40)}" is cut off whole`);
						break;
					}
				} else if (left < edges.left - 1 || right > edges.right + 1) {
					found.add(`"${text.data.trim().slice(0, 40)}" sticks out of its box`);
					break;
				}
				// A box with a place of its own may stand over an edge (the time between two steps).
				if (position === 'absolute' || position === 'fixed') break;
			}
		}
		return [...found];
	});
}

/** What sticks out of `root` sideways (the page, or a frame open above it), and its controls
 * smaller than `target` (with their hit area). */
async function measure(root: Locator, target: number) {
	return root.evaluate((root, target) => {
		const page = root === document.documentElement;
		const overflow = page
			? document.documentElement.scrollWidth - window.innerWidth
			: root.scrollWidth - root.clientWidth;
		const small: string[] = [];
		const controls = root.querySelectorAll<HTMLElement>(
			'a[href], button, [role="button"], [role="menuitem"], input:not([type="hidden"]), select, textarea, [role="switch"], [role="combobox"]'
		);
		const px = (value: string) => (value.endsWith('px') ? parseFloat(value) : 0);
		for (const element of controls) {
			const box = element.getBoundingClientRect();
			if (box.width === 0 || box.height === 0) continue;
			// `data-small-target`: an exception DESIGN.md names ("Touch targets"). A word in running
			// text (`p`) is no target of its own, nor a value in a description (`dd`); an `inline`
			// button beside a value is ("Buttons").
			if (element.closest('[aria-hidden="true"], .sr-only, [data-small-target], p')) continue;
			if (!element.closest('[data-inline]') && element.closest('dd')) continue;
			let [w, h] = [box.width, box.height];
			// A field inside its label or its frame (the search box, the date input; no taller than a
			// field) takes the pointer on the whole of it.
			if (element.matches('input, select, textarea')) {
				const parent = element.parentElement;
				const frame =
					element.closest('label') ??
					(parent &&
					parent.querySelectorAll('a[href], button, input, select, textarea').length === 1 &&
					parent.getBoundingClientRect().height <= 64
						? parent
						: null);
				if (frame) {
					const outer = frame.getBoundingClientRect();
					[w, h] = [Math.max(w, outer.width), Math.max(h, outer.height)];
				}
			}
			// A larger invisible hit area (`after:absolute after:-inset-*`) counts: around the
			// element when it is positioned, else around the box it is placed in; not where it is
			// not drawn (`display: none`). Its insets start inside the border of what it is placed in.
			const after = getComputedStyle(element, '::after');
			if (after.position === 'absolute' && after.content !== 'none' && after.display !== 'none') {
				const placed = getComputedStyle(element).position !== 'static';
				const base = placed ? element : (element.offsetParent ?? element);
				const outer = base.getBoundingClientRect();
				const edge = getComputedStyle(base);
				const wide = outer.width - px(edge.borderLeftWidth) - px(edge.borderRightWidth);
				const high = outer.height - px(edge.borderTopWidth) - px(edge.borderBottomWidth);
				w = Math.max(w, wide - px(after.left) - px(after.right));
				h = Math.max(h, high - px(after.top) - px(after.bottom));
			}
			if (w + 0.5 < target || h + 0.5 < target) {
				const name = (element.getAttribute('aria-label') ?? element.textContent ?? '').trim();
				small.push(
					`${element.tagName.toLowerCase()} ${Math.round(w)}×${Math.round(h)} ${name.slice(0, 40)}`
				);
			}
		}
		return { overflow, small };
	}, target);
}

/** A frame a page opens above itself: where, how it opens, and how it goes again. */
interface Frame {
	name: string;
	path: () => string;
	open: (page: Page) => Promise<void>;
	/** Only on a phone (the sheets). */
	phone?: boolean;
}

const FRAMES: Frame[] = [
	{
		name: 'navigation sheet',
		path: () => '/ui/documents',
		open: (page) => page.getByRole('button', { name: 'Open navigation' }).click(),
		phone: true
	},
	{
		name: 'filter sheet',
		path: () => '/ui/documents',
		open: (page) => page.getByRole('button', { name: 'Filters', exact: true }).click(),
		phone: true
	},
	{
		name: 'dialog (upload)',
		path: () => '/ui/inbox',
		open: (page) => page.getByRole('button', { name: 'Upload', exact: true }).first().click()
	},
	{
		name: 'form dialog (new space)',
		path: () => '/ui/spaces',
		open: (page) => page.getByRole('button', { name: 'New space' }).click()
	},
	{
		name: 'editor (contact)',
		path: () => '/ui/admin/master-data',
		open: (page) =>
			page
				.getByRole('button', { name: new RegExp(NAME) })
				.first()
				.click()
	},
	{
		name: 'question (delete a webhook)',
		path: () => `/ui/webhooks/${made.webhook}`,
		open: (page) => page.getByRole('button', { name: new RegExp(`^Delete “${NAME}`) }).click()
	},
	{
		name: 'menu (more of a document)',
		path: () => `/ui/documents/${made.document}`,
		open: (page) => page.getByRole('button', { name: 'More actions', exact: true }).click()
	}
];

/** The frame that lies on top: a dialog, a sheet, a question or a menu. */
const frameOf = (page: Page) =>
	page.locator('[role="dialog"], [role="alertdialog"], [role="menu"]').last();

test.beforeAll(async ({ admin }) => {
	made.contact = (await admin.call('post', '/contacts', { name: LONG })).id;
	made.tag = (await admin.call('post', '/tags', { name: LONG })).id;
	// A type with a title pattern has a rule of its own, which the list of rules shows.
	made.type = (
		await admin.call('post', '/document-types', { name: LONG, title_pattern: '{{ contact }}' })
	).id;
	made.field = (
		await admin.call('post', '/fields', {
			name: LONG,
			data_type: 'text',
			document_type_ids: [made.type]
		})
	).id;
	made.space = (await admin.call('post', '/spaces', { name: LONG })).id;
	made.rule = (
		await admin.call('post', '/rules', {
			name: LONG,
			triggers: ['change'],
			conditions: { all: [{ field: 'contact', op: 'missing' }] },
			actions: [{ type: 'add_tags', tag_ids: [made.tag] }],
			enabled: false
		})
	).id;
	made.webhook = (
		await admin.call('post', '/webhooks', {
			name: LONG,
			url: 'https://hooks.example.invalid/lekto',
			active: false
		})
	).id;
	made.mailbox = (
		await admin.call('post', '/mailboxes', {
			name: LONG,
			host: 'imap.example.invalid',
			port: 993,
			security: 'tls',
			username: 'john.doe',
			password: '12345',
			enabled: false
		})
	).id;
	// The rules of the channels take what they take for the admin.
	const me = (await admin.call('get', '/auth/me')) as { user: { id: string } };
	made.mailRule = (
		await admin.call('post', '/mail-rules', {
			mailbox_id: made.mailbox,
			name: LONG,
			user_id: me.user.id,
			enabled: false
		})
	).id;
	// Never read: its path is not there.
	made.folder = (
		await admin.call('post', '/intake-folders', {
			name: LONG,
			path: `/${NAME}`,
			enabled: false
		})
	).id;
	made.folderRule = (
		await admin.call('post', '/folder-rules', {
			folder_id: made.folder,
			name: LONG,
			user_id: me.user.id,
			enabled: false
		})
	).id;
	[made.document, made.trashed] = await admin.uploadProcessed(NAME, `${NAME} trash`);
	await admin.call('delete', `/documents/${made.trashed}`);
	// A deleted user, with an empty personal space; none where the instance has one already.
	const users = (await admin.call('get', '/users')) as { deleted_at: string | null }[];
	if (!users.some((user) => user.deleted_at)) {
		const user = (
			await admin.call('post', '/users', {
				username: NAME,
				role: 'user',
				password: `${NAME}-password`
			})
		).id;
		const removal = (await admin.call('get', `/users/${user}/removal`)) as {
			blocking_spaces: { space_id: string }[];
		};
		await admin.call('delete', `/users/${user}`, {
			spaces: removal.blocking_spaces.map(({ space_id }) => ({ space_id, remove: true }))
		});
	}
	await admin.call('post', `/documents/${made.document}/move`, { space_id: made.space });
	await admin.call('patch', `/documents/${made.document}`, {
		contact_id: made.contact,
		document_type_id: made.type,
		tag_ids: [made.tag],
		document_date: '2026-03-12'
	});
	// A resubmission and a retention date of hand: the card of the document draws "Remove" and
	// "Reset" only for these, and measures them with the others.
	await admin.call('put', `/documents/${made.document}/resubmission`, {
		day: '2030-06-01',
		note: ''
	});
	await admin.call('put', `/documents/${made.document}/retention`, { until: '2035-01-01' });
});

test.afterAll(async ({ admin }) => {
	await admin.discardDocuments(made.document);
	await admin.discard('/documents/trash', made.trashed); // there already
	await admin.discard('/mail-rules', made.mailRule);
	await admin.discard('/folder-rules', made.folderRule);
	await admin.discard('/mailboxes', made.mailbox);
	await admin.discard('/intake-folders', made.folder);
	await admin.discard('/webhooks', made.webhook);
	await admin.discard('/rules', made.rule);
	await admin.discard('/spaces', made.space);
	await admin.discard('/fields', made.field);
	await admin.discard('/document-types', made.type);
	await admin.discard('/tags', made.tag);
	await admin.discard('/contacts', made.contact);
});

for (const size of WIDTHS) {
	test(`every area holds the layout rules at ${size.width} px`, async ({ browser }) => {
		const context = await browser.newContext({
			viewport: { width: size.width, height: size.height },
			hasTouch: size.phone
		});
		const page = await context.newPage();
		const problems = watch(page);
		await signIn(page);

		const findings: string[] = [];
		const pages = [
			...[...PATHS, ...madePaths()].map((path) => ({ name: path, path, enter: UNFOLD[path] })),
			...STATES
		];
		for (const { name, path, enter } of pages) {
			await page.goto(path);
			await page.waitForLoadState('networkidle');
			await enter?.(page);
			// A page that fell to the error page is a finding.
			const fallen = await page.getByTestId(ERROR_PAGE).count();
			if (fallen > 0) findings.push(`${name}: the error page`);
			const { overflow, small } = await measure(page.locator('html'), size.target);
			if (overflow > 1) findings.push(`${name}: ${overflow} px wider than the window`);
			for (const control of small) findings.push(`${name}: ${control}`);
			for (const text of await spilled(page.locator('html'))) findings.push(`${name}: ${text}`);
			for (const step of await squeezed(page)) findings.push(`${name}: ${step}`);
		}
		// What a page opens above itself: the frame alone, the page behind it was measured.
		for (const frame of FRAMES) {
			if (frame.phone && !size.phone) continue;
			await page.goto(frame.path());
			await page.waitForLoadState('networkidle');
			await frame.open(page);
			const layer = frameOf(page);
			await layer.waitFor();
			// Let it come to rest: a sheet slides in.
			await page.waitForTimeout(400);
			const { overflow, small } = await measure(layer, size.target);
			if (overflow > 1) findings.push(`${frame.name}: ${overflow} px wider than itself`);
			for (const control of small) findings.push(`${frame.name}: ${control}`);
			for (const text of await spilled(layer)) findings.push(`${frame.name}: ${text}`);
		}
		expect(findings).toEqual([]);
		expect(problems).toEqual([]);
		await context.close();
	});
}

// Beside the documents, lenses and filters higher than the window: the sidebar scrolls as a whole,
// and none of its parts is cut to fit (web/DESIGN.md, "Filter bar").
test('the sidebar beside the documents scrolls as a whole in a low window', async ({ browser }) => {
	const context = await browser.newContext({ viewport: { width: 1280, height: 600 } });
	const page = await context.newPage();
	const problems = watch(page);
	await signIn(page);
	await page.goto('/ui/documents');
	await page.waitForLoadState('networkidle');

	const sidebar = await page
		.getByRole('complementary', { name: 'Filters' })
		.locator(':scope > div')
		.evaluate((box) => ({
			scrolls: box.scrollHeight > box.clientHeight + 1,
			cut: [...box.children]
				.filter((part) => part.scrollHeight > part.clientHeight + 1)
				.map((part) => `${part.tagName}: ${part.clientHeight} of ${part.scrollHeight} px`)
		}));
	expect(sidebar.scrolls).toBe(true);
	expect(sidebar.cut).toEqual([]);
	expect(problems).toEqual([]);
	await context.close();
});

// A phone held sideways, and what its keyboard leaves of the window.
const SIDEWAYS = { width: 844, height: 390 };
const BESIDE_KEYBOARD = { width: 844, height: 190 };
/** What scrolls in a frame has at least the height of two fields with their labels. */
const ROOM = 120;

const LOW_FRAMES: Frame[] = [
	...FRAMES,
	{
		name: 'editor (the pages of a PDF)',
		path: () => `/ui/documents/${made.document}`,
		open: async (page) => {
			await page.getByRole('button', { name: 'More actions', exact: true }).click();
			await page.getByRole('menuitem', { name: 'Edit PDF' }).click();
		}
	},
	{
		name: 'calendar (the day of a resubmission)',
		path: () => `/ui/documents/${made.document}`,
		open: async (page) => {
			await page.getByRole('button', { name: 'Resubmit', exact: true }).first().click();
			await frameOf(page).getByRole('button', { name: 'Choose in the calendar' }).click();
		}
	}
];

/** What of a frame lies outside the window, what scrolls in it with less than `ROOM`, and, under
 * a finger (`touch`), its fields whose text is smaller than 16 px. */
async function pinched(layer: Locator, touch: boolean) {
	return layer.evaluate(
		(layer, { room, touch }) => {
			const found: string[] = [];
			const { top, bottom } = layer.getBoundingClientRect();
			const outside = Math.round(Math.max(-top, bottom - window.innerHeight));
			if (outside > 0) found.push(`${outside} px outside the window`);
			for (const part of layer.querySelectorAll<HTMLElement>(':not(textarea)')) {
				if (!/auto|scroll/.test(getComputedStyle(part).overflowY)) continue;
				if (part.scrollHeight > part.clientHeight + 1 && part.clientHeight < room) {
					found.push(`${part.clientHeight} px for what scrolls`);
				}
			}
			if (!touch) return found;
			const typed = layer.querySelectorAll<HTMLElement>(
				'input:not([type="checkbox"], [type="radio"], [type="file"], [type="color"], [hidden]), textarea, select'
			);
			for (const field of typed) {
				const size = parseFloat(getComputedStyle(field).fontSize);
				if (field.getClientRects().length > 0 && size < 16) {
					found.push(`"${field.getAttribute('aria-label') ?? field.id}" in ${size} px`);
				}
			}
			return found;
		},
		{ room: ROOM, touch }
	);
}

// A head and a foot that stay leave a low window nothing between them (web/DESIGN.md, "Dialogs,
// sheets, editors").
test('every frame has its room on a phone held sideways', async ({ browser, browserName }) => {
	// Firefox knows no phone, whose pointer is a finger.
	const touch = browserName === 'chromium';
	const context = await browser.newContext({
		viewport: SIDEWAYS,
		hasTouch: true,
		...(touch && { isMobile: true })
	});
	const page = await context.newPage();
	const problems = watch(page);
	await signIn(page);
	// "Edit PDF" needs the pages of an archive.
	await seenArchived(page, [made.document]);

	const findings: string[] = [];
	for (const frame of LOW_FRAMES) {
		await page.setViewportSize(SIDEWAYS);
		await page.goto(frame.path());
		await page.waitForLoadState('networkidle');
		await frame.open(page);
		const layer = frameOf(page);
		await layer.waitFor();
		// Let it come to rest: a sheet slides in.
		await page.waitForTimeout(400);
		for (const finding of await pinched(layer, touch)) findings.push(`${frame.name}: ${finding}`);
		const field = layer.locator('input:not([type="file"], [type="checkbox"]), textarea').first();
		if ((await field.count()) === 0) continue;
		await page.setViewportSize(BESIDE_KEYBOARD);
		await page.waitForFunction((height) => window.innerHeight === height, BESIDE_KEYBOARD.height);
		// As the browser does once its keyboard stands.
		await field.evaluate((field) => {
			field.focus();
			field.scrollIntoView({ block: 'nearest' });
		});
		// The whole of it but for a rounded pixel.
		await expect.soft(field, `${frame.name}: its field`).toBeInViewport({ ratio: 0.95 });
	}
	expect(findings).toEqual([]);
	expect(problems).toEqual([]);
	await context.close();
});
