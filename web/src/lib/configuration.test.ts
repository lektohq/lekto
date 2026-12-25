import { describe, expect, it } from 'vitest';
import {
	bySection,
	bySource,
	departs,
	isSet,
	leading,
	matches,
	sharedRole,
	variableOf,
	workerLeads,
	type ConfigSetting,
	type ConfigValue
} from './configuration.ts';

function value(value: string | null, source: ConfigValue['source'] = 'default'): ConfigValue {
	return { value, is_set: value !== null, source, secret_file: null };
}

function setting(name: string, section: string | null, more: Partial<ConfigSetting> = {}) {
	return {
		name,
		key: name.replace('_', '.'),
		section,
		role: 'both',
		secret: false,
		default: null,
		api: value(null),
		worker: null,
		differs: false,
		...more
	} satisfies ConfigSetting;
}

describe('the settings of the tab "Konfiguration"', () => {
	it('names the variable of a setting', () => {
		expect(variableOf('master_data_contact_match_threshold')).toBe(
			'LEKTO_MASTER_DATA_CONTACT_MATCH_THRESHOLD'
		);
	});

	it('groups those set by their source, the environment first', () => {
		const level = setting('log_level', 'log', { api: value('DEBUG', 'file') });
		const host = setting('db_host', 'db', { api: value('postgres', 'environment') });
		const port = setting('db_port', 'db', { api: value('5432') });
		expect([level, host, port].filter(isSet)).toEqual([level, host]);
		expect(bySource([level, host, port])).toEqual([
			{ source: 'environment', settings: [host] },
			{ source: 'file', settings: [level] }
		]);
		expect(bySource([port])).toEqual([]);
	});

	it("takes the worker's value of a setting only the worker reads, once it reported it", () => {
		const url = value('http://ollama:11434/v1', 'environment');
		const alone = setting('llm_base_url', 'llm', { role: 'worker', worker: url });
		expect(workerLeads(alone)).toBe(true);
		expect(leading(alone)).toBe(url);
		expect(isSet(alone)).toBe(true);
		expect(bySource([alone])).toEqual([{ source: 'environment', settings: [alone] }]);
		// Before the worker reports, and for a setting both read, the API's counts.
		const early = setting('llm_base_url', 'llm', { role: 'worker' });
		expect(workerLeads(early)).toBe(false);
		expect(leading(early)).toBe(early.api);
		expect(isSet(early)).toBe(false);
		const both = setting('vision_base_url', 'vision', { worker: url });
		expect(leading(both)).toBe(both.api);
		expect(isSet(both)).toBe(false);
	});

	it('names the default only where a value set departs from it', () => {
		const level = setting('log_level', 'log', { default: 'INFO' });
		expect(departs(level, value('DEBUG', 'file'))).toBe(true);
		expect(departs(level, value('INFO', 'environment'))).toBe(false);
		expect(departs(level, value('INFO'))).toBe(false);
		expect(departs(setting('db_host', 'db'), value('postgres', 'environment'))).toBe(false);
	});

	it('names the service a whole section is read by', () => {
		const model = setting('llm_model', 'llm', { role: 'worker' });
		const seed = setting('llm_seed', 'llm', { role: 'worker' });
		const port = setting('api_port', 'api', { role: 'api' });
		expect(sharedRole([model, seed])).toBe('worker');
		expect(sharedRole([model, port])).toBeNull();
	});

	it('finds a setting by its name, its variable or a value', () => {
		const level = setting('log_level', 'log', {
			api: value('DEBUG', 'environment'),
			worker: value('WARNING', 'file')
		});
		const key = setting('llm_api_key', 'llm', {
			secret: true,
			api: { value: null, is_set: true, source: 'file', secret_file: '/run/secrets/llm' }
		});
		expect(matches(level, '  ')).toBe(true);
		expect(matches(level, 'LOG_LEV')).toBe(true);
		expect(matches(level, 'lekto_log')).toBe(true);
		expect(matches(level, 'debug')).toBe(true);
		expect(matches(level, 'warning')).toBe(true);
		expect(matches(level, 'info')).toBe(false);
		expect(matches(key, 'secrets/llm')).toBe(true);
		const theirs = setting('llm_api_key', 'llm', {
			secret: true,
			role: 'worker',
			worker: { value: null, is_set: true, source: 'file', secret_file: '/run/secrets/w' }
		});
		expect(matches(theirs, 'secrets/w')).toBe(true);
	});

	it('groups by section in their order, those without one first', () => {
		const sections = bySection([
			setting('log_level', 'log'),
			setting('db_host', 'db'),
			setting('role', null),
			setting('log_format', 'log'),
			setting('secret_key', null)
		]);
		expect(sections.map(({ name, settings }) => [name, settings.map((one) => one.name)])).toEqual([
			[null, ['role', 'secret_key']],
			['log', ['log_level', 'log_format']],
			['db', ['db_host']]
		]);
	});
});
