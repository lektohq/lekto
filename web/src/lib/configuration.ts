// Why it is built so: `.knowledge/decisions/2026-12-07-settings-page.md`.
import type { components } from '#lib/api/schema.ts';

export type Configuration = components['schemas']['ConfigurationOut'];
export type ConfigSetting = components['schemas']['SettingOut'];
export type ConfigValue = components['schemas']['SettingValueOut'];

/** What the tab "Konfiguration" shows: every setting, those set (not by their default) or
 * those where the worker's value is not the API's. */
export const CONFIGURATION_VIEWS = ['all', 'set', 'differs'] as const;
export type ConfigurationView = (typeof CONFIGURATION_VIEWS)[number];

/** The variable of a setting: `log_level` is `LEKTO_LOG_LEVEL`. */
export function variableOf(name: string): string {
	return `LEKTO_${name.toUpperCase()}`;
}

/** Whether `setting` belongs in `view`. */
export function inView(setting: ConfigSetting, view: ConfigurationView): boolean {
	if (view === 'set') return setting.api.source !== 'default';
	if (view === 'differs') return setting.differs;
	return true;
}

/** Whether `setting` matches the search `query`: its name, its variable or its value in either
 * service, regardless of case; an empty query matches all. */
export function matches(setting: ConfigSetting, query: string): boolean {
	const needle = query.trim().toLowerCase();
	if (!needle) return true;
	const texts = [setting.name, setting.api.value, setting.worker?.value, setting.api.secret_file];
	return texts.some((text) => text?.toLowerCase().includes(needle));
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
