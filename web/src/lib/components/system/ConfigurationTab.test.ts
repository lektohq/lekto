import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { fakeApi } from '#lib/testing/api.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Configuration, ConfigSetting } from '#lib/configuration.ts';
import ConfigurationTab from './ConfigurationTab.svelte';

const API = {
	host: 'lekto-api',
	version: '0.21.0',
	config_file: '/config/lekto.yaml',
	recorded_at: null
};

function configuration(worker: boolean): Configuration {
	const level: ConfigSetting = {
		name: 'log_level',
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
		settings: [role, level, key]
	};
}

function serve(worker: boolean) {
	vi.stubGlobal('fetch', fakeApi({ 'GET /api/v1/configuration': () => configuration(worker) }));
}

describe('ConfigurationTab', () => {
	it('shows the settings set by their source, a secret only as set and its file', async () => {
		serve(false);
		render(ConfigurationTab);
		expect(await screen.findByText('log_level')).toBeTruthy();
		expect(screen.getByText('/config/lekto.yaml')).toBeTruthy();
		expect(screen.getByText(m.configuration_worker_none())).toBeTruthy();
		expect(screen.getByText(m.configuration_from_environment())).toBeTruthy();
		expect(
			screen.getByText(m.configuration_from_file({ path: '/config/lekto.yaml' }))
		).toBeTruthy();
		expect(screen.getByText('DEBUG')).toBeTruthy();
		expect(screen.getByText(m.configuration_default_value({ value: 'INFO' }))).toBeTruthy();
		expect(screen.getByText(m.configuration_secret_set())).toBeTruthy();
		expect(
			screen.getByText(m.configuration_secret_file({ path: '/run/secrets/llm' }))
		).toBeTruthy();
		// What stands on its default is only counted, and nothing differs without a worker.
		expect(screen.queryByText('role')).toBeNull();
		expect(screen.getByText(m.configuration_defaults_rest_one())).toBeTruthy();
		expect(screen.queryByText(m.configuration_differs_title())).toBeNull();
	});

	it('puts first what differs in the worker, and says it in the row too', async () => {
		serve(true);
		render(ConfigurationTab);
		const card = await screen.findByRole('region', { name: m.configuration_differs_title() });
		expect(within(card).getByText('log_level')).toBeTruthy();
		expect(within(card).getByText('DEBUG')).toBeTruthy();
		expect(within(card).getByText('INFO')).toBeTruthy();
		expect(within(card).queryByText('llm_api_key')).toBeNull();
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
		expect(screen.getByText('llm_api_key')).toBeTruthy();
		const sections = screen.getByRole('group', { name: m.configuration_sections() });
		// The section where the worker differs carries a dot.
		const log = within(sections).getByRole('button', { name: /^log/ });
		expect(within(log).getByText(m.configuration_differs_title())).toBeTruthy();

		const llm = within(sections).getByRole('button', { name: /^llm/ });
		await fireEvent.click(llm);
		expect(llm.getAttribute('aria-pressed')).toBe('true');
		expect(screen.queryByText('role')).toBeNull();
		expect(screen.getByText('llm_api_key')).toBeTruthy();
		expect(screen.getByText(new RegExp(m.configuration_role_worker()))).toBeTruthy();
		await fireEvent.click(log);
		expect(screen.getAllByText('log_level').length).toBeGreaterThan(0);
		await fireEvent.click(llm);
		await fireEvent.click(log);
		expect(screen.getByText('role')).toBeTruthy();
	});

	it('finds a setting by its name, its variable or a value', async () => {
		serve(false);
		render(ConfigurationTab);
		await screen.findByText('log_level');
		const search = screen.getByLabelText(m.configuration_search());
		await fireEvent.input(search, { target: { value: 'secrets' } });
		expect(screen.queryByText('log_level')).toBeNull();
		expect(screen.getByText('llm_api_key')).toBeTruthy();
		await fireEvent.input(search, { target: { value: 'LEKTO_LOG' } });
		expect(screen.getByText('log_level')).toBeTruthy();
		expect(screen.queryByText('llm_api_key')).toBeNull();
		await fireEvent.input(search, { target: { value: 'nothing like it' } });
		expect(screen.getByText(m.configuration_none_found())).toBeTruthy();

		// Under "Alle" a search goes through every section, those set or not.
		await fireEvent.click(screen.getByRole('button', { name: m.configuration_show_all() }));
		await fireEvent.input(search, { target: { value: 'all' } });
		expect(screen.getByText('role')).toBeTruthy();
		expect(screen.queryByText('log_level')).toBeNull();
	});
});
