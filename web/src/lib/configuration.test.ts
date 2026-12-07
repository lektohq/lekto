import { describe, expect, it } from 'vitest';
import {
	bySection,
	inView,
	matches,
	variableOf,
	type ConfigSetting,
	type ConfigValue
} from './configuration.ts';

function value(value: string | null, source: ConfigValue['source'] = 'default'): ConfigValue {
	return { value, is_set: value !== null, source, secret_file: null };
}

function setting(name: string, section: string | null, more: Partial<ConfigSetting> = {}) {
	return {
		name,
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

	it('shows all, those set or those that differ', () => {
		const level = setting('log_level', 'log', { api: value('DEBUG', 'file') });
		const host = setting('db_host', 'db', { differs: true });
		expect([level, host].filter((one) => inView(one, 'all'))).toEqual([level, host]);
		expect([level, host].filter((one) => inView(one, 'set'))).toEqual([level]);
		expect([level, host].filter((one) => inView(one, 'differs'))).toEqual([host]);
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
		expect(matches(level, 'debug')).toBe(true);
		expect(matches(level, 'warning')).toBe(true);
		expect(matches(level, 'info')).toBe(false);
		expect(matches(key, 'secrets/llm')).toBe(true);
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
