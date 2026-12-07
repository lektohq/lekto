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
	it('shows each setting with its source, a secret only as set and its file', async () => {
		serve(false);
		render(ConfigurationTab);
		expect(await screen.findByText('log_level')).toBeTruthy();
		expect(screen.getByText('/config/lekto.yaml')).toBeTruthy();
		expect(screen.getByText(m.configuration_worker_none())).toBeTruthy();
		expect(screen.getByText('LEKTO_LOG_LEVEL')).toBeTruthy();
		expect(screen.getByText('DEBUG')).toBeTruthy();
		expect(screen.getByText(m.configuration_source_file())).toBeTruthy();
		expect(screen.getByText(m.configuration_secret_set())).toBeTruthy();
		expect(
			screen.getByText(m.configuration_secret_file({ path: '/run/secrets/llm' }))
		).toBeTruthy();
		// Without a worker's view there is no column of it, nor anything that differs.
		expect(screen.queryByRole('columnheader', { name: m.configuration_col_worker() })).toBeNull();
		expect(within(screen.getByRole('table')).queryByText(m.configuration_differs())).toBeNull();
	});

	it('marks where the worker differs, and shows only those', async () => {
		serve(true);
		render(ConfigurationTab);
		const note = await screen.findByText(m.configuration_differs_note_one());
		expect(note).toBeTruthy();
		expect(screen.getByText(/lekto-worker/)).toBeTruthy();
		expect(screen.getAllByText(m.configuration_same())).toHaveLength(2);

		await fireEvent.click(
			screen.getByRole('button', { name: new RegExp(m.configuration_view_differs()) })
		);
		const table = screen.getByRole('table');
		expect(within(table).getByText('log_level')).toBeTruthy();
		expect(within(table).queryByText('llm_api_key')).toBeNull();
		// The worker's value and the default.
		expect(within(table).getAllByText('INFO')).toHaveLength(2);
		expect(within(table).getByText(m.configuration_differs())).toBeTruthy();
	});

	it('finds a setting by what is typed', async () => {
		serve(false);
		render(ConfigurationTab);
		await screen.findByText('log_level');
		await fireEvent.input(screen.getByLabelText(m.configuration_search()), {
			target: { value: 'secrets' }
		});
		expect(screen.queryByText('log_level')).toBeNull();
		expect(screen.getByText('llm_api_key')).toBeTruthy();
		await fireEvent.input(screen.getByLabelText(m.configuration_search()), {
			target: { value: 'nothing like it' }
		});
		expect(screen.getByText(m.configuration_none_found())).toBeTruthy();
	});
});
