// Why it is built so: `.knowledge/decisions/2026-12-07-settings-page.md`.
import type { components } from '#lib/api/schema.ts';

export type Configuration = components['schemas']['ConfigurationOut'];
export type ConfigSetting = components['schemas']['SettingOut'];
export type ConfigValue = components['schemas']['SettingValueOut'];

/** The page of the docs that names every setting. */
export const CONFIGURATION_REFERENCE = 'https://docs.lekto.dev/reference/configuration/';

/** What the tab "Konfiguration" shows: the settings set, by where they come from, or every
 * setting, by its section. */
export const CONFIGURATION_VIEWS = ['set', 'all'] as const;
export type ConfigurationView = (typeof CONFIGURATION_VIEWS)[number];

/** The variable of a setting: `log_level` is `LEKTO_LOG_LEVEL`. */
export function variableOf(name: string): string {
	return `LEKTO_${name.toUpperCase()}`;
}

/** Whether the API took `setting` from the environment or the file, not from its default. */
export function isSet(setting: ConfigSetting): boolean {
	return setting.api.source !== 'default';
}

/** Whether `setting` matches the search `query`: its name, its variable or its value in either
 * service, regardless of case; an empty query matches all. */
export function matches(setting: ConfigSetting, query: string): boolean {
	const needle = query.trim().toLowerCase();
	if (!needle) return true;
	const texts = [
		variableOf(setting.name),
		setting.api.value,
		setting.worker?.value,
		setting.api.secret_file
	];
	return texts.some((text) => text?.toLowerCase().includes(needle));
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

/** The settings among `settings` that are set, by where the API took them from: the
 * environment first, as it wins over the file; a source without any is left out. */
export function bySource(settings: readonly ConfigSetting[]): ConfigSource[] {
	return (['environment', 'file'] as const)
		.map((source) => ({ source, settings: settings.filter((one) => one.api.source === source) }))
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
