// Why it is built so: `.knowledge/decisions/2026-12-07-settings-page.md`.
import type { components } from '#lib/api/schema.ts';
import { matchesWords, searchWords } from '#lib/picking.ts';

export type Configuration = components['schemas']['ConfigurationOut'];
export type ConfigSetting = components['schemas']['SettingOut'];
export type ConfigValue = components['schemas']['SettingValueOut'];

/** The page of the docs that names every setting. */
export const CONFIGURATION_REFERENCE = 'https://docs.lekto.dev/reference/configuration/';

/** What the tab "Konfiguration" shows: the settings set, by where they come from, or every
 * setting, by its section. */
export const CONFIGURATION_VIEWS = ['set', 'all'] as const;
export type ConfigurationView = (typeof CONFIGURATION_VIEWS)[number];

/** What stands for a secret that is set: never its value, nor its length. */
export const SECRET_MASK = '********';

/** The tone of the badge of a source (web/DESIGN.md, "Badges"): the environment, which wins,
 * in the accent, the file as a note, the default muted. */
export const SOURCE_TONES = {
	environment: 'primary',
	file: 'note',
	default: 'muted'
} as const satisfies Record<ConfigValue['source'], string>;

/** Whether `value` comes from anywhere: from the environment or the file, or from a default
 * that holds something. An empty default comes from nowhere, and its row names no source. */
export function hasSource(value: ConfigValue): boolean {
	return value.source !== 'default' || value.is_set;
}

/** The variable of a setting: `log_level` is `LEKTO_LOG_LEVEL`. */
export function variableOf(name: string): string {
	return `LEKTO_${name.toUpperCase()}`;
}

/** Whether the worker's value of `setting` is the one that acts: the setting is one only the
 * worker reads, and the worker reported it. */
export function workerLeads(setting: ConfigSetting): boolean {
	return setting.role === 'worker' && setting.worker !== null;
}

/** The value that acts: the worker's where it leads (`workerLeads`), else the API's. */
export function leading(setting: ConfigSetting): ConfigValue {
	return workerLeads(setting) && setting.worker ? setting.worker : setting.api;
}

/** Whether the value that acts (`leading`) is taken from the environment or the file, not from
 * its default. */
export function isSet(setting: ConfigSetting): boolean {
	return leading(setting).source !== 'default';
}

/** Whether `setting` matches the search `query`: its name with dots (`db.host`), its flat name
 * and variable (`db_host`, `LEKTO_DB_HOST`) or its value in either service, word
 * by word as every search in this browser (`picking.ts`). */
export function matches(setting: ConfigSetting, query: string): boolean {
	const texts = [
		setting.key,
		variableOf(setting.name),
		setting.api.value,
		setting.worker?.value,
		setting.api.secret_file,
		setting.worker?.secret_file
	];
	return matchesWords(texts.filter(Boolean).join('\n'), searchWords(query));
}

/** Whether the default of `setting` is worth naming beside `value`: it has one and `value` is
 * another. */
export function departs(setting: ConfigSetting, value: ConfigValue): boolean {
	return setting.default !== null && value.source !== 'default' && value.value !== setting.default;
}

export interface ConfigSource {
	source: 'environment' | 'file';
	settings: ConfigSetting[];
}

/** The settings among `settings` that are set, by where their value that acts (`leading`) is
 * taken from: the environment first, as it wins over the file; a source without any is left
 * out. */
export function bySource(settings: readonly ConfigSetting[]): ConfigSource[] {
	return (['environment', 'file'] as const)
		.map((source) => ({
			source,
			settings: settings.filter((one) => leading(one).source === source)
		}))
		.filter((group) => group.settings.length > 0);
}

export interface ConfigSection {
	/** The section of the configuration file; null for the settings without one. */
	name: string | null;
	settings: ConfigSetting[];
}

/** `settings` by their section, in the order they come; those without one first. */
export function bySection(settings: readonly ConfigSetting[]): ConfigSection[] {
	const sections: ConfigSection[] = [];
	for (const setting of settings) {
		const found = sections.find((section) => section.name === setting.section);
		if (found) found.settings.push(setting);
		else sections.push({ name: setting.section, settings: [setting] });
	}
	return sections.sort((a, b) => (a.name === null ? -1 : b.name === null ? 1 : 0));
}

/** The service that reads every one of `settings`, or null where they differ. */
export function sharedRole(settings: readonly ConfigSetting[]): ConfigSetting['role'] | null {
	const roles = new Set(settings.map((setting) => setting.role));
	return roles.size === 1 ? settings[0].role : null;
}
