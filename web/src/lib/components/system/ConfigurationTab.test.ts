import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { fakeApi, inTurn, problem } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import { formatMoment } from '#lib/i18n.ts';
import { SECRET_MASK, type Configuration, type ConfigSetting } from '#lib/configuration.ts';
import ConfigurationTab from './ConfigurationTab.svelte';

const API = {
	host: 'lekto-api',
	version: '0.21.0',
	config_file: '/config/lekto.yaml',
	recorded_at: null,
	time_zone: null
};
const DATES = { last_day: null, last_at: null, next_at: null };

function configuration(worker: boolean): Configuration {
	const level: ConfigSetting = {
		name: 'log_level',
		key: 'log.level',
		section: 'log',
		role: 'both',
		secret: false,
		default: 'INFO',
		api: { value: 'DEBUG', is_set: true, source: 'file', secret_file: null },
		worker: worker ? { value: 'INFO', is_set: true, source: 'default', secret_file: null } : null,
		differs: worker
	};
	const key: ConfigSetting = {
		name: 'llm_api_key',
		key: 'llm.api_key',
		section: 'llm',
		role: 'worker',
		secret: true,
		default: null,
		api: { value: null, is_set: true, source: 'environment', secret_file: '/run/secrets/llm' },
		worker: worker
			? { value: null, is_set: true, source: 'environment', secret_file: '/run/secrets/llm' }
			: null,
		differs: false
	};
	const role: ConfigSetting = {
		name: 'role',
		key: 'role',
		section: null,
		role: 'both',
		secret: false,
		default: 'all',
		api: { value: 'all', is_set: true, source: 'default', secret_file: null },
		worker: worker ? { value: 'all', is_set: true, source: 'default', secret_file: null } : null,
		differs: false
	};
	return {
		api: API,
		worker: worker ? { ...API, host: 'lekto-worker', recorded_at: '2026-12-07T21:00:00Z' } : null,
		settings: [role, level, key],
		dates: DATES
	};
}

function serveBody(body: Configuration) {
	vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/configuration': () => body }));
}

function serve(worker: boolean) {
	serveBody(configuration(worker));
}

describe('ConfigurationTab', () => {
	it('shows the settings set by their source, a secret only as set and its file', async () => {
		serve(false);
		render(ConfigurationTab);
		expect(await screen.findByText('log.level')).toBeTruthy();
		expect(screen.getAllByText('/config/lekto.yaml').length).toBeGreaterThan(0);
		expect(screen.getByText(m.configuration_worker_none())).toBeTruthy();
		// Each group's head names its source by its badge, the file by its path.
		const environment = screen.getByRole('heading', {
			name: m.configuration_source_environment()
		});
		expect(environment.querySelector('[data-slot="badge"]')?.className).toContain('text-brand');
		const file = screen.getByRole('heading', {
			name: `${m.configuration_source_file()} /config/lekto.yaml`
		});
		expect(file.querySelector('[data-slot="badge"]')?.className).toContain('text-note-foreground');
		expect(screen.getByText('DEBUG')).toBeTruthy();
		// The default beside a value apart from it: its badge, then the value.
		const level = rowsOf('log.level')[0];
		const standard = within(level).getByText(m.configuration_source_default());
		expect(standard.getAttribute('data-slot')).toBe('badge');
		expect(standard.className).toContain('text-muted-foreground');
		expect(level.textContent).toMatch(new RegExp(`${m.configuration_source_default()}\\s*INFO`));
		// A secret set is its mask, and "set" to a screen reader.
		expect(screen.getByText(SECRET_MASK).getAttribute('aria-hidden')).toBe('true');
		expect(screen.getByText(m.configuration_secret_set()).className).toContain('sr-only');
		expect(
			screen.getByText(m.configuration_secret_file({ path: '/run/secrets/llm' }))
		).toBeTruthy();
		// What stands on its default is only counted, and nothing differs without a worker.
		expect(screen.queryByText('role')).toBeNull();
		expect(screen.getByText(m.configuration_defaults_rest_one())).toBeTruthy();
		expect(screen.queryByText(m.configuration_differs_title())).toBeNull();
	});

	it('says that the settings could not be read, and reads them on request', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/configuration': inTurn(
					() => problem(500, { detail: 'boom' }),
					() => configuration(true)
				)
			})
		);
		render(ConfigurationTab);
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		await fireEvent.click(screen.getByRole('button', { name: m.retry() }));
		await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
		expect(screen.queryByText(m.loading())).toBeNull();
	});

	it('names the time zone and the runs of the rules by date', async () => {
		const body = configuration(true);
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/configuration': () => ({
					...body,
					worker: { ...body.worker!, time_zone: 'Europe/Berlin' },
					dates: {
						last_day: '2027-03-17',
						last_at: '2027-03-17T06:00:00Z',
						next_at: '2027-03-18T06:00:00Z'
					}
				})
			})
		);
		render(ConfigurationTab);
		expect(
			await screen.findByText(m.configuration_time_zone_set({ zone: 'Europe/Berlin' }))
		).toBeTruthy();
		expect(
			screen.getByText(
				m.configuration_dates_runs({
					next: formatMoment('2027-03-18T06:00:00Z'),
					last: formatMoment('2027-03-17T06:00:00Z')
				})
			)
		).toBeTruthy();
	});

	it("marks the API's time zone where it is not the worker's", async () => {
		const body = configuration(true);
		const zones = (api: string | null, worker: string | null) =>
			fakeApi({
				'GET /api/v1/configuration': () => ({
					...body,
					api: { ...body.api, time_zone: api },
					worker: { ...body.worker!, time_zone: worker }
				})
			});
		const differs = m.configuration_time_zone_api({
			zone: m.configuration_time_zone_set({ zone: 'Europe/Berlin' })
		});
		vi.stubGlobal('fetch', zones('Europe/Berlin', null));
		const { unmount } = render(ConfigurationTab);
		// The worker's zone, which the rules by date run in, and the API's in yellow.
		expect(await screen.findByText(m.configuration_time_zone_unset())).toBeTruthy();
		expect(screen.getByText(differs).className).toContain('text-lane-yellow-foreground');
		unmount();

		vi.stubGlobal('fetch', zones('Europe/Berlin', 'Europe/Berlin'));
		render(ConfigurationTab);
		expect(
			await screen.findByText(m.configuration_time_zone_set({ zone: 'Europe/Berlin' }))
		).toBeTruthy();
		expect(screen.queryByText(differs)).toBeNull();
	});

	it('says when TZ is not set and no run is queued yet', async () => {
		serve(false);
		render(ConfigurationTab);
		expect(await screen.findByText(m.configuration_time_zone_unset())).toBeTruthy();
		expect(screen.getByText(m.configuration_dates_none())).toBeTruthy();
	});

	it('says that the rules by date have not run yet where only the next run is known', async () => {
		const next_at = '2027-03-18T06:00:00Z';
		serveBody({ ...configuration(false), dates: { ...DATES, next_at } });
		render(ConfigurationTab);
		const text = m.configuration_dates_first({ next: formatMoment(next_at) });
		expect(await screen.findByText(text)).toBeTruthy();
	});

	it('breaks a long path of the configuration file in the heading of its group', async () => {
		serve(false);
		render(ConfigurationTab);
		const heading = await screen.findByRole('heading', {
			name: `${m.configuration_source_file()} /config/lekto.yaml`
		});
		expect(within(heading).getByText('/config/lekto.yaml').classList.contains('break-all')).toBe(
			true
		);
	});

	it('puts first what differs in the worker, and says it in the row too', async () => {
		serve(true);
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		expect(within(card).getByText('log.level')).toBeTruthy();
		expect(within(card).getByText('DEBUG')).toBeTruthy();
		expect(within(card).getByText('INFO')).toBeTruthy();
		expect(within(card).queryByText('llm.api_key')).toBeNull();
		expect(screen.getByText(/lekto-worker/)).toBeTruthy();
		expect(
			screen.getByText(
				m.configuration_worker_says({ value: 'INFO', source: m.configuration_source_default() })
			)
		).toBeTruthy();
	});

	it('shows all settings by section, narrowed to the sections chosen', async () => {
		serve(true);
		render(ConfigurationTab);
		await fireEvent.click(await screen.findByRole('button', { name: m.configuration_show_all() }));
		expect(screen.getByText('role')).toBeTruthy();
		expect(screen.getByText('llm.api_key')).toBeTruthy();
		const sections = screen.getByRole('group', { name: m.configuration_sections() });
		// The section where the worker differs carries a dot.
		const log = within(sections).getByRole('button', { name: /^log/ });
		expect(within(log).getByText(m.configuration_differs_title())).toBeTruthy();

		const llm = within(sections).getByRole('button', { name: /^llm/ });
		await fireEvent.click(llm);
		expect(llm.getAttribute('aria-pressed')).toBe('true');
		expect(screen.queryByText('role')).toBeNull();
		expect(screen.getByText('llm.api_key')).toBeTruthy();
		expect(screen.getByText(new RegExp(m.configuration_role_worker()))).toBeTruthy();
		await fireEvent.click(log);
		expect(screen.getAllByText('log.level').length).toBeGreaterThan(0);
		await fireEvent.click(llm);
		await fireEvent.click(log);
		expect(screen.getByText('role')).toBeTruthy();
	});

	it('finds a setting by its name with dots, its flat name, its variable or a value', async () => {
		serve(false);
		render(ConfigurationTab);
		await screen.findByText('log.level');
		const search = screen.getByLabelText(m.configuration_search());
		await fireEvent.input(search, { target: { value: 'secrets' } });
		expect(screen.queryByText('log.level')).toBeNull();
		expect(screen.getByText('llm.api_key')).toBeTruthy();
		await fireEvent.input(search, { target: { value: 'LEKTO_LOG' } });
		expect(screen.getByText('log.level')).toBeTruthy();
		expect(screen.queryByText('llm.api_key')).toBeNull();
		// By the name a row shows, and by the flat name of the file.
		await fireEvent.input(search, { target: { value: 'llm.api' } });
		expect(screen.getByText('llm.api_key')).toBeTruthy();
		expect(screen.queryByText('log.level')).toBeNull();
		await fireEvent.input(search, { target: { value: 'log_lev' } });
		expect(screen.getByText('log.level')).toBeTruthy();
		await fireEvent.input(search, { target: { value: 'nothing like it' } });
		expect(screen.getByText(m.configuration_none_found())).toBeTruthy();

		// Under "Alle" too a search goes through every section, those set or not.
		await fireEvent.input(search, { target: { value: '' } });
		await fireEvent.click(screen.getByRole('button', { name: m.configuration_show_all() }));
		await fireEvent.input(search, { target: { value: 'all' } });
		expect(screen.getByText('role')).toBeTruthy();
		expect(screen.queryByText('log.level')).toBeNull();
	});

	it('searches every setting from "Gesetzt", those on their default too, until emptied', async () => {
		serve(false);
		render(ConfigurationTab);
		await screen.findByText('log.level');
		const search = screen.getByLabelText(m.configuration_search());
		// `role` stands on its default: "Gesetzt" only counts it.
		await fireEvent.input(search, { target: { value: 'LEKTO_ROLE' } });
		expect(screen.getByText('role')).toBeTruthy();
		expect(screen.queryByText(m.configuration_none_found())).toBeNull();
		expect(screen.getByRole('group', { name: m.configuration_sections() })).toBeTruthy();
		// The matches are shown, not counted as standing on their default.
		expect(screen.queryByText(m.configuration_defaults_rest_one())).toBeNull();
		const views = screen.getByRole('group', { name: m.configuration_view() });
		expect(within(views).getByRole('button', { name: /^Set/ }).getAttribute('aria-pressed')).toBe(
			'true'
		);

		await fireEvent.input(search, { target: { value: '' } });
		expect(screen.queryByText('role')).toBeNull();
		expect(screen.getByText(m.configuration_defaults_rest_one())).toBeTruthy();
		expect(screen.queryByRole('group', { name: m.configuration_sections() })).toBeNull();
	});
});

/** A secret the API reads from the environment; the worker too, from `workerFile`, if it is
 * `known` there. */
function serveSecret(workerFile: string | null, known = true) {
	const key: ConfigSetting = {
		name: 'llm_api_key',
		key: 'llm.api_key',
		section: 'llm',
		role: 'both',
		secret: true,
		default: null,
		api: { value: null, is_set: true, source: 'environment', secret_file: '/run/secrets/llm-a' },
		worker: {
			value: null,
			is_set: known,
			source: known ? 'environment' : 'default',
			secret_file: workerFile
		},
		differs: true
	};
	const body: Configuration = {
		api: API,
		worker: { ...API, host: 'lekto-worker', recorded_at: '2026-12-07T21:00:00Z' },
		settings: [key],
		dates: DATES
	};
	serveBody(body);
}

describe('ConfigurationTab, a secret that differs only by its file', () => {
	it('names the file of each service in the card and in the row', async () => {
		serveSecret('/run/secrets/llm-b');
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		expect(
			within(card).getByText(
				new RegExp(m.configuration_secret_file({ path: '/run/secrets/llm-a' }))
			)
		).toBeTruthy();
		expect(
			within(card).getByText(
				new RegExp(m.configuration_secret_file({ path: '/run/secrets/llm-b' }))
			)
		).toBeTruthy();
		// Set in both: the mask of each, never "not set".
		expect(within(card).getAllByText(SECRET_MASK)).toHaveLength(2);
		expect(within(card).queryByText(m.configuration_unset())).toBeNull();
		const row = screen
			.getAllByText(new RegExp(m.configuration_secret_file({ path: '/run/secrets/llm-b' })))
			.filter((element) => !card.contains(element));
		expect(row.length).toBe(1);
		expect(row[0].textContent).toContain(
			m.configuration_worker_says({
				value: SECRET_MASK,
				source: m.configuration_source_environment()
			})
		);
	});

	it('names the file of the API where the worker reads none', async () => {
		serveSecret(null);
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		const named = within(card).getAllByText(
			new RegExp(m.configuration_secret_file({ path: '/run/secrets/llm-a' }))
		);
		expect(named.length).toBe(1);
		expect(within(card).queryByText(/llm-b/)).toBeNull();
	});
});

const ENV = (value: string | null) => ({
	value,
	is_set: value !== null,
	source: 'environment' as const,
	secret_file: null
});
const DEFAULT = (value: string) => ({
	value,
	is_set: true,
	source: 'default' as const,
	secret_file: null
});

/** Settings with empty values, one on its default though set, and one the worker lacks. */
function serveMixed() {
	const base = { secret: false, default: null, differs: false };
	const settings: ConfigSetting[] = [
		{
			...base,
			name: 'log_level',
			key: 'log.level',
			section: 'log',
			role: 'both',
			default: 'INFO',
			api: { value: 'DEBUG', is_set: true, source: 'file', secret_file: null },
			worker: DEFAULT('INFO'),
			differs: true
		},
		{
			...base,
			name: 'db_port',
			key: 'db.port',
			section: 'db',
			role: 'both',
			default: '5432',
			api: ENV('5432'),
			worker: ENV('5432')
		},
		{
			...base,
			name: 'db_host',
			key: 'db.host',
			section: 'db',
			role: 'both',
			default: 'localhost',
			api: DEFAULT('localhost'),
			worker: DEFAULT('localhost')
		},
		{
			...base,
			name: 'ocr_lang',
			key: 'ocr.lang',
			section: 'ocr',
			role: 'worker',
			api: ENV(null),
			worker: ENV(null)
		},
		{
			...base,
			name: 'new_option',
			key: 'new.option',
			section: 'beta',
			role: 'api',
			api: { value: 'on', is_set: true, source: 'file', secret_file: null },
			worker: null,
			differs: true
		}
	];
	const body: Configuration = {
		api: API,
		worker: { ...API, host: 'lekto-worker', recorded_at: '2026-12-07T21:00:00Z' },
		settings,
		dates: DATES
	};
	serveBody(body);
}

/** The rows of `name` outside the card "Different in the worker". */
function rowsOf(name: string): HTMLElement[] {
	const card = screen.queryByRole('region', { name: m.configuration_differs_title() });
	return screen
		.getAllByText(name)
		.map((element) => element.closest('li') as HTMLElement)
		.filter((row) => row && !card?.contains(row));
}

describe('ConfigurationTab, what a row and a section say', () => {
	it('names the source of the worker in the card, and where it does not know a setting', async () => {
		serveMixed();
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		const known = within(card).getByText('log.level').closest('li') as HTMLElement;
		expect(within(known).getByText(m.configuration_source_file())).toBeTruthy();
		expect(within(known).getByText(m.configuration_source_default())).toBeTruthy();
		// How many differ, of the five settings.
		expect(within(card).getByText('2').getAttribute('data-slot')).toBe('badge');
		const unknown = within(card).getByText('new.option').closest('li') as HTMLElement;
		expect(within(unknown).getByText(m.configuration_worker_unknown())).toBeTruthy();
		expect(
			within(rowsOf('new.option')[0]).getByText(m.configuration_worker_unknown())
		).toBeTruthy();
	});

	it('counts the settings set, and says "not set" for an empty value', async () => {
		serveMixed();
		render(ConfigurationTab);
		await screen.findByRole('region', { name: m.configuration_differs_title() });
		// Set: log_level, db_port, ocr_lang, new_option; all: five.
		const views = screen.getByRole('group', { name: m.configuration_view() });
		expect(within(views).getByRole('button', { name: /^Set/ }).textContent).toContain('4');
		expect(within(views).getByRole('button', { name: /^All/ }).textContent).toContain('5');
		expect(screen.getByText(m.configuration_defaults_rest_one())).toBeTruthy();
		expect(within(rowsOf('ocr.lang')[0]).getByText(m.configuration_unset())).toBeTruthy();
		// The default is named only where the value departs from it.
		expect(rowsOf('log.level')[0].textContent).toContain(
			`${m.configuration_source_default()} INFO`
		);
		expect(
			within(rowsOf('db.port')[0]).queryByText(new RegExp(m.configuration_source_default()))
		).toBeNull();
	});

	it('counts the settings of each source, and says which of the two wins', async () => {
		serveMixed();
		render(ConfigurationTab);
		const head = async (name: string | RegExp) =>
			(await screen.findByRole('heading', { name })).parentElement!;
		// Two of the four set each.
		const environment = await head(m.configuration_source_environment());
		expect(within(environment).getByText('2')).toBeTruthy();
		expect(within(environment).getByText(m.configuration_from_environment_hint())).toBeTruthy();
		const file = await head(new RegExp(`^${m.configuration_source_file()}`));
		expect(within(file).getByText('2')).toBeTruthy();
		expect(within(file).getByText(m.configuration_from_file_hint())).toBeTruthy();
	});

	it('names the source of every row and the setting count of a section under "All"', async () => {
		serveMixed();
		render(ConfigurationTab);
		await fireEvent.click(await screen.findByRole('button', { name: m.configuration_show_all() }));
		// The source is in the head of a group under "Set", in each row under "All".
		expect(
			within(rowsOf('db.port')[0]).getByText(m.configuration_source_environment())
		).toBeTruthy();
		expect(within(rowsOf('log.level')[0]).getByText(m.configuration_source_file())).toBeTruthy();
		const host = rowsOf('db.host')[0];
		expect(within(host).getByText(m.configuration_source_default())).toBeTruthy();
		// A value on its default is muted, so that what is set stands out.
		expect(within(host).getByText('localhost').className).toContain('text-muted-foreground');
		expect(within(rowsOf('db.port')[0]).getByText('5432').className).not.toContain(
			'text-muted-foreground'
		);
		expect(host.textContent).not.toContain(`${m.configuration_source_default()} localhost`);
		expect(
			screen.getByText(
				m.configuration_section_line({
					role: m.configuration_role_both(),
					state: m.configuration_section_set({ set: '1', total: '2' })
				})
			)
		).toBeTruthy();
		expect(
			screen.getByText(
				m.configuration_section_line({
					role: m.configuration_role_worker(),
					state: m.configuration_section_set({ set: '1', total: '1' })
				})
			)
		).toBeTruthy();
	});

	it('marks with a dot only the sections where the worker differs', async () => {
		serveMixed();
		render(ConfigurationTab);
		await fireEvent.click(await screen.findByRole('button', { name: m.configuration_show_all() }));
		const sections = screen.getByRole('group', { name: m.configuration_sections() });
		for (const [name, dot] of [
			['log', true],
			['db', false],
			['ocr', false],
			['beta', true]
		] as const) {
			const chip = within(sections).getByRole('button', { name: new RegExp(`^${name}`) });
			expect(within(chip).queryByText(m.configuration_differs_title()) !== null).toBe(dot);
		}
	});
});

/** The split setup: the language model set in the worker alone, its model in both but other,
 * and the role, which each service has its own of. */
function serveSplit(worker: boolean, source: 'environment' | 'file' = 'environment') {
	const base = { section: 'llm', role: 'worker' as const, secret: false, default: null };
	const settings: ConfigSetting[] = [
		{
			name: 'role',
			key: 'role',
			section: null,
			role: 'both',
			secret: false,
			default: 'all',
			api: ENV('api'),
			worker: worker ? ENV('worker') : null,
			differs: false
		},
		{
			...base,
			name: 'llm_base_url',
			key: 'llm.base_url',
			api: { value: null, is_set: false, source: 'default', secret_file: null },
			worker: worker ? { ...ENV('http://ollama:11434/v1'), source } : null,
			differs: false
		},
		{
			...base,
			name: 'llm_model',
			key: 'llm.model',
			api: ENV('model-a'),
			worker: worker ? ENV('model-b') : null,
			differs: worker
		}
	];
	const body: Configuration = {
		api: { ...API, config_file: null },
		worker: worker
			? {
					...API,
					host: 'lekto-worker',
					config_file: '/config/worker.yaml',
					recorded_at: '2026-12-07T21:00:00Z'
				}
			: null,
		settings,
		dates: DATES
	};
	serveBody(body);
}

describe('ConfigurationTab, a setting only the worker reads', () => {
	it("shows and counts the worker's value, and names the API's where that differs", async () => {
		serveSplit(true);
		render(ConfigurationTab);
		await screen.findByText(/lekto-worker/);
		// Set: role, llm_base_url (the worker's) and llm_model.
		const views = screen.getByRole('group', { name: m.configuration_view() });
		expect(within(views).getByRole('button', { name: /^Set/ }).textContent).toContain('3');
		const url = rowsOf('llm.base_url')[0];
		expect(within(url).getByText('http://ollama:11434/v1')).toBeTruthy();
		expect(
			within(url).queryByText(
				new RegExp(m.configuration_worker_says({ value: '.+', source: '.+' }))
			)
		).toBeNull();
		const model = rowsOf('llm.model')[0];
		expect(within(model).getByText('model-b')).toBeTruthy();
		expect(
			within(model).getByText(
				m.configuration_api_says({
					value: 'model-a',
					source: m.configuration_source_environment()
				})
			)
		).toBeTruthy();
		const card = screen.getByRole('region', { name: m.configuration_differs_title() });
		expect(within(card).queryByText('role')).toBeNull();
		expect(within(card).queryByText('llm.base_url')).toBeNull();
		expect(within(card).getByText('llm.model')).toBeTruthy();
	});

	it("names the worker's file where only the worker reads one", async () => {
		serveSplit(true, 'file');
		render(ConfigurationTab);
		const name = `${m.configuration_source_file()} /config/worker.yaml`;
		expect(await screen.findByRole('heading', { name })).toBeTruthy();
	});

	it("shows the API's value while the worker has not reported", async () => {
		serveSplit(false);
		render(ConfigurationTab);
		await screen.findByText(m.configuration_worker_none());
		expect(screen.queryByText('llm.base_url')).toBeNull();
		expect(within(rowsOf('llm.model')[0]).getByText('model-a')).toBeTruthy();
		await fireEvent.click(screen.getByRole('button', { name: m.configuration_show_all() }));
		expect(within(rowsOf('llm.base_url')[0]).getByText(m.configuration_unset())).toBeTruthy();
	});
});

describe('ConfigurationTab, the source of a value', () => {
	it('shows each source as a badge in its tone, and none where nothing gives a value', async () => {
		const base = { section: 'db', role: 'both' as const, secret: false, differs: false };
		const settings: ConfigSetting[] = [
			{
				...base,
				name: 'db_type',
				key: 'db.type',
				default: 'sqlite',
				api: ENV('postgres'),
				worker: null
			},
			{
				...base,
				name: 'db_host',
				key: 'db.host',
				default: null,
				api: { value: 'postgres', is_set: true, source: 'file', secret_file: null },
				worker: null
			},
			{
				...base,
				name: 'db_port',
				key: 'db.port',
				default: '5432',
				api: DEFAULT('5432'),
				worker: null
			},
			{
				...base,
				name: 'db_sslmode',
				key: 'db.sslmode',
				default: null,
				api: { value: null, is_set: false, source: 'default', secret_file: null },
				worker: null
			}
		];
		const body: Configuration = { api: API, worker: null, settings, dates: DATES };
		serveBody(body);
		render(ConfigurationTab);
		await fireEvent.click(await screen.findByRole('button', { name: m.configuration_show_all() }));
		const badge = (name: string) =>
			rowsOf(name)[0].querySelector('[data-slot="badge"]') as HTMLElement | null;
		expect(badge('db.type')?.textContent).toBe(m.configuration_source_environment());
		expect(badge('db.type')?.className).toContain('text-brand');
		expect(badge('db.host')?.className).toContain('text-note-foreground');
		expect(badge('db.port')?.className).toContain('text-muted-foreground');
		// An empty default: not set, and no badge that would name a source.
		const ssl = rowsOf('db.sslmode')[0];
		expect(within(ssl).getByText(m.configuration_unset())).toBeTruthy();
		expect(badge('db.sslmode')).toBeNull();
		// The default beside a value apart from it, with a space between the word and the value.
		expect(rowsOf('db.type')[0].textContent).toMatch(
			new RegExp(`${m.configuration_source_default()}\\s+sqlite`)
		);
	});
});

describe('ConfigurationTab, all settings alike', () => {
	const settings = configuration(false).settings;

	it('says that none is set where all stand on their default', async () => {
		serveBody({ ...configuration(false), settings: settings.slice(0, 1) });
		render(ConfigurationTab);
		expect(await screen.findByText(m.configuration_none_set())).toBeTruthy();
	});

	it('counts none on their default where all are set', async () => {
		serveBody({ ...configuration(false), settings: settings.slice(1) });
		render(ConfigurationTab);
		await screen.findByText('log.level');
		expect(screen.queryByText(m.configuration_defaults_rest({ count: '0' }))).toBeNull();
		expect(screen.queryByRole('button', { name: m.configuration_show_all() })).toBeNull();
	});
});

describe('ConfigurationTab, a secret only one service has', () => {
	it('says of the worker that it is not set, in the card and in the row', async () => {
		serveSecret(null, false);
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		expect(within(card).getAllByText(SECRET_MASK)).toHaveLength(1);
		expect(within(card).getByText(m.configuration_unset())).toBeTruthy();
		const says = m.configuration_worker_says({
			value: m.configuration_unset(),
			source: m.configuration_source_default()
		});
		expect(within(rowsOf('llm.api_key')[0]).getByText(says)).toBeTruthy();
	});
});
