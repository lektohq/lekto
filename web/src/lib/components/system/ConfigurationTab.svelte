<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import AlertDot from '#lib/components/AlertDot.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import {
		bySection,
		bySource,
		CONFIGURATION_REFERENCE,
		departs,
		hasSource,
		isSet,
		leading,
		matches,
		SECRET_MASK,
		sharedRole,
		SOURCE_TONES,
		workerLeads,
		type ConfigSection,
		type ConfigSetting,
		type ConfigValue,
		type Configuration,
		type ConfigurationView
	} from '#lib/configuration.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { TONE_TEXT } from '#lib/tones.ts';
	import { cn } from '#lib/utils.ts';

	// The tab "Konfiguration" of the page "System", for who manages the system (web/DESIGN.md, "System page"): what
	// differs in the worker first, then the settings set, by where they come from, or all of them
	// by section, narrowed by the chips of the sections; a search goes through all of them, as
	// "Alle" shows them, until it is emptied again; a row is the name over its value on a
	// phone, the worker's for a setting only the worker reads (`leading`). Secrets only as set or
	// not, and their file. Read only: the settings come from the environment and the file.
	let configuration = $state<Configuration | null>(null);
	let problem = $state<string | null>(null);
	let view = $state<ConfigurationView>('set');
	let query = $state('');
	/** The sections "Alle" is narrowed to, by `keyOf`; none: every section. */
	let chosen = $state<string[]>([]);

	async function load() {
		problem = null;
		try {
			configuration = await unwrap(api.GET('/api/v1/configuration'));
		} catch (error) {
			problem = describeError(error);
		}
	}

	onMount(load);

	const settings = $derived(configuration?.settings ?? []);
	const differing = $derived(settings.filter((setting) => setting.differs));
	const setCount = $derived(settings.filter(isSet).length);
	const found = $derived(settings.filter((setting) => matches(setting, query)));
	/** What the card shows: while the search holds text, its matches among all settings as
	 * "Alle" does; else the view chosen. */
	const shownView = $derived<ConfigurationView>(query.trim() !== '' ? 'all' : view);
	const groups = $derived(bySource(settings.filter(isSet)));
	const sections = $derived(bySection(settings));
	const shown = $derived(
		bySection(found).filter((one) => chosen.length === 0 || chosen.includes(keyOf(one)))
	);

	/** A section by its name, '' for the settings without one. */
	function keyOf(one: ConfigSection): string {
		return one.name ?? '';
	}

	function toggle(one: ConfigSection) {
		const key = keyOf(one);
		chosen = chosen.includes(key) ? chosen.filter((other) => other !== key) : [...chosen, key];
	}
	const SOURCES: Record<ConfigValue['source'], () => string> = {
		environment: m.configuration_source_environment,
		file: m.configuration_source_file,
		default: m.configuration_source_default
	};
	const ROLES: Record<ConfigSetting['role'], () => string> = {
		api: m.configuration_role_api,
		worker: m.configuration_role_worker,
		both: m.configuration_role_both
	};

	/** The configuration file the settings from a file come from: the API's, else the worker's
	 * (where only settings the worker reads come from it). */
	function fileOf(configuration: Configuration): string {
		return configuration.api.config_file ?? configuration.worker?.config_file ?? '';
	}

	function serviceLine(service: Configuration['api']): string {
		return m.configuration_service_line({ host: service.host, version: service.version });
	}

	/** A fact at the top; `differs`: what the API has where the worker's differs. */
	type Fact = { label: string; text: string; mono: boolean; differs?: string | null };

	const facts = $derived.by((): Fact[] => {
		if (!configuration) return [];
		const { api: own, worker } = configuration;
		return [
			{
				label: m.configuration_file(),
				text: own.config_file ?? m.configuration_file_none(),
				mono: own.config_file !== null
			},
			{ label: m.configuration_col_api(), text: serviceLine(own), mono: false },
			{
				label: m.configuration_col_worker(),
				text: worker
					? m.configuration_worker_recorded({
							service: serviceLine(worker),
							moment: formatMoment(worker.recorded_at ?? '')
						})
					: m.configuration_worker_none(),
				mono: false
			},
			{
				label: m.configuration_time_zone(),
				text: zoneText(worker ?? own),
				mono: false,
				differs:
					worker && zoneOf(worker) !== zoneOf(own)
						? m.configuration_time_zone_api({ zone: zoneText(own) })
						: null
			},
			{ label: m.configuration_dates(), text: datesText(configuration.dates), mono: false }
		];
	});

	/** The time zone days are counted in: the worker's, which runs the rules by date. Where the
	 * API's is another, the fact says it as a setting that differs. */
	function zoneText(service: Configuration['api']): string {
		return service.time_zone
			? m.configuration_time_zone_set({ zone: service.time_zone })
			: m.configuration_time_zone_unset();
	}

	/** The zone `TZ` names in a service; null where it is not set. */
	function zoneOf(service: Configuration['api']): string | null {
		return service.time_zone ?? null;
	}

	/** The next and the last run of the rules by date. */
	function datesText(dates: Configuration['dates']): string {
		if (!dates.next_at) return m.configuration_dates_none();
		const next = formatMoment(dates.next_at);
		return dates.last_at
			? m.configuration_dates_runs({ next, last: formatMoment(dates.last_at) })
			: m.configuration_dates_first({ next });
	}

	/** A value as words: a secret as its mask or not set, an empty one as not set. */
	function valueText(setting: ConfigSetting, value: ConfigValue): string {
		if (setting.secret) return value.is_set ? SECRET_MASK : m.configuration_unset();
		return value.value ?? m.configuration_unset();
	}

	/** The line under a row that differs: the value of the service not shown (the worker's, or
	 * the API's where the worker's leads), or that the worker does not know the setting. */
	function differenceText(setting: ConfigSetting): string {
		const [other, says] = workerLeads(setting)
			? [setting.api, m.configuration_api_says]
			: [setting.worker, m.configuration_worker_says];
		if (!other) return m.configuration_worker_unknown();
		const text = says({ value: valueText(setting, other), source: SOURCES[other.source]() });
		return text + fileSuffix(other);
	}

	/** What follows a secret's source where it is read from a file: the file, else nothing. */
	function fileSuffix(value: ConfigValue): string {
		return value.secret_file
			? ` · ${m.configuration_secret_file({ path: value.secret_file })}`
			: '';
	}

	type Part =
		| { kind: 'source'; source: ConfigValue['source'] }
		| { kind: 'default'; value: string }
		| { kind: 'text'; text: string; mono: boolean };

	/** What follows a value: the badge of its source (unless its group says so, or nothing
	 * gives it a value), the file of a secret or the default where the value departs from it,
	 * and who reads it (where the services of its section differ). */
	function noteOf(
		setting: ConfigSetting,
		own: ConfigValue,
		source: boolean,
		role: boolean
	): Part[] {
		const parts: Part[] = [];
		if (source && hasSource(own)) parts.push({ kind: 'source', source: own.source });
		if (own.secret_file) {
			const text = m.configuration_secret_file({ path: own.secret_file });
			parts.push({ kind: 'text', text, mono: true });
		} else if (departs(setting, own)) {
			parts.push({ kind: 'default', value: setting.default ?? '' });
		}
		if (role) parts.push({ kind: 'text', text: ROLES[setting.role](), mono: false });
		return parts;
	}

	function sectionName(name: string | null): string {
		return name ?? m.configuration_no_section();
	}

	/** What a section's head says: which service reads it, where all agree, and how many set. */
	function sectionLine(one: ConfigSection): string {
		const role = sharedRole(one.settings);
		const set = m.configuration_section_set({
			set: formatNumber(one.settings.filter(isSet).length),
			total: formatNumber(one.settings.length)
		});
		return role ? m.configuration_section_line({ role: ROLES[role](), state: set }) : set;
	}
</script>

<!-- A value; one on its default or not set is muted, so that what is set stands out. A secret
     set is its mask, said as "set" to a screen reader. -->
{#snippet value(setting: ConfigSetting, own: ConfigValue)}
	<span
		class={cn(
			'min-w-0 break-all',
			own.is_set && 'font-mono',
			(!own.is_set || own.source === 'default') && 'text-muted-foreground'
		)}
	>
		{#if setting.secret && own.is_set}
			<span aria-hidden="true">{SECRET_MASK}</span>
			<span class="sr-only">{m.configuration_secret_set()}</span>
		{:else}
			{valueText(setting, own)}
		{/if}
	</span>
{/snippet}

<!-- The badge of a source, with the file a secret is read from. -->
{#snippet origin(own: ConfigValue)}
	<span class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
		<Badge variant={SOURCE_TONES[own.source]}>{SOURCES[own.source]()}</Badge>
		{#if own.secret_file}
			<span class="font-mono break-all">
				{m.configuration_secret_file({ path: own.secret_file })}
			</span>
		{/if}
	</span>
{/snippet}

<!-- The parts after a value, side by side: see `noteOf`. -->
{#snippet note(parts: Part[])}
	<span class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
		{#each parts as part, index (index)}
			{#if part.kind === 'source'}
				<Badge variant={SOURCE_TONES[part.source]}>{SOURCES[part.source]()}</Badge>
			{:else if part.kind === 'default'}
				<span class="inline-flex min-w-0 items-center gap-x-1.5">
					<Badge variant={SOURCE_TONES.default}>{m.configuration_source_default()}</Badge>
					<span class="font-mono break-all text-foreground">{part.value}</span>
				</span>
			{:else}
				<span class={cn(part.mono && 'font-mono break-all')}>{part.text}</span>
			{/if}
		{/each}
	</span>
{/snippet}

{#snippet row(setting: ConfigSetting, all: boolean, role: boolean)}
	{@const own = leading(setting)}
	<li
		class="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 border-t py-2.5 text-meta sm:grid sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)] sm:gap-x-4"
	>
		<span class="basis-full font-mono font-medium break-all">{setting.key}</span>
		{@render value(setting, own)}
		{@render note(noteOf(setting, own, all, role))}
		{#if setting.differs}
			<span class="basis-full text-xs {TONE_TEXT.yellow} sm:col-span-2 sm:col-start-2">
				{differenceText(setting)}
			</span>
		{/if}
	</li>
{/snippet}

{#snippet sectionRows(one: ConfigSection)}
	{@const mixed = sharedRole(one.settings) === null}
	<div
		class="-mx-3 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 rounded-md bg-muted/60 px-3 py-2"
	>
		<h2 class={cn('text-md font-semibold', one.name !== null && 'font-mono')}>
			{sectionName(one.name)}
		</h2>
		<p class="text-meta text-muted-foreground">{sectionLine(one)}</p>
	</div>
	<ul class="mt-1 [&>li:first-child]:border-t-0">
		{#each one.settings as setting (setting.name)}
			{@render row(setting, true, mixed)}
		{/each}
	</ul>
{/snippet}

<section class="flex flex-col gap-4" aria-label={m.system_tab_configuration()}>
	{#if problem}
		<LoadProblem {problem} onretry={load} />
	{:else if !configuration}
		<Loading />
	{:else}
		<dl
			class="grid grid-cols-[3.75rem_minmax(0,1fr)] gap-x-2.5 gap-y-1 text-meta sm:flex sm:flex-wrap sm:gap-x-7"
		>
			{#each facts as fact, index (index)}
				<div class="contents sm:flex sm:gap-2">
					<dt class="text-muted-foreground">{fact.label}</dt>
					<dd class={cn('break-words', fact.mono && 'font-mono')}>
						{fact.text}
						{#if fact.differs}
							<span class="block text-xs {TONE_TEXT.yellow}">{fact.differs}</span>
						{/if}
					</dd>
				</div>
			{/each}
		</dl>

		{#if differing.length > 0}
			<Card.Root size="lg" as="section" aria-labelledby="configuration-differs">
				<div class="flex flex-wrap items-center gap-x-2.5 gap-y-1">
					<Card.Title id="configuration-differs">{m.configuration_differs_title()}</Card.Title>
					<Badge variant="yellow">{formatNumber(differing.length)}</Badge>
					<Card.Description class="basis-full sm:basis-auto">
						{m.configuration_differs_hint()}
					</Card.Description>
				</div>
				<div
					aria-hidden="true"
					class="mt-3 grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)] gap-x-4 pb-1.5 text-xs text-muted-foreground max-sm:hidden"
				>
					<span>{m.configuration_col_name()}</span>
					<span>{m.configuration_col_api()}</span>
					<span>{m.configuration_col_worker()}</span>
				</div>
				<ul class="max-sm:mt-2">
					{#each differing as setting (setting.name)}
						<li
							class="grid grid-cols-2 gap-x-4 gap-y-1 border-t py-2.5 text-meta sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)]"
						>
							<span class="col-span-2 font-mono font-medium break-all sm:col-span-1">
								{setting.key}
							</span>
							<span class="flex flex-col">
								<span class="text-xs text-muted-foreground sm:sr-only">
									{m.configuration_col_api()}
								</span>
								{@render value(setting, setting.api)}
								<span class="mt-1">{@render origin(setting.api)}</span>
							</span>
							<span class="flex flex-col {TONE_TEXT.yellow}">
								<span class="text-xs sm:sr-only">{m.configuration_col_worker()}</span>
								{#if setting.worker}
									<span class={cn('break-all', setting.worker.is_set && 'font-mono')}>
										{valueText(setting, setting.worker)}
									</span>
									<span class="mt-1">{@render origin(setting.worker)}</span>
								{:else}
									<span>{m.configuration_worker_unknown()}</span>
								{/if}
							</span>
						</li>
					{/each}
				</ul>
			</Card.Root>
		{/if}

		<div class="flex flex-wrap items-center justify-between gap-3">
			<Segmented
				label={m.configuration_view()}
				value={view}
				onchange={(value) => (view = value as ConfigurationView)}
				options={[
					{ value: 'set', label: m.configuration_view_set(), count: formatNumber(setCount) },
					{
						value: 'all',
						label: m.configuration_view_all(),
						count: formatNumber(settings.length)
					}
				]}
			/>
			<SearchField
				bind:value={query}
				label={m.configuration_search()}
				placeholder={m.configuration_search_placeholder()}
				class="w-full sm:w-72"
			/>
		</div>

		<Card.Root size="lg">
			{#if shownView === 'set'}
				{#if groups.length === 0}
					<EmptyNote>{m.configuration_none_set()}</EmptyNote>
				{/if}
				{#each groups as group, index (group.source)}
					<div
						class={cn(
							'-mx-3 flex flex-wrap items-center gap-x-3 gap-y-0.5 rounded-md bg-muted/60 px-3 py-2',
							index > 0 && 'mt-5'
						)}
					>
						<h2 class="flex min-w-0 flex-wrap items-center gap-x-2 text-sm font-semibold">
							<Badge variant={SOURCE_TONES[group.source]}>{SOURCES[group.source]()}</Badge>
							{#if group.source === 'file'}
								<span class="font-mono break-all">{fileOf(configuration)}</span>
							{/if}
						</h2>
						<span class="text-meta text-muted-foreground tabular-nums">
							{formatNumber(group.settings.length)}
						</span>
						<span class="text-xs text-muted-foreground">
							{group.source === 'environment'
								? m.configuration_from_environment_hint()
								: m.configuration_from_file_hint()}
						</span>
					</div>
					<ul class="mt-1 [&>li:first-child]:border-t-0">
						{#each group.settings as setting (setting.name)}
							{@render row(setting, false, false)}
						{/each}
					</ul>
				{/each}
				{#if setCount > 0 && setCount < settings.length}
					<div
						class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 border-t pt-3 text-meta text-muted-foreground"
					>
						<span>
							{settings.length - setCount === 1
								? m.configuration_defaults_rest_one()
								: m.configuration_defaults_rest({
										count: formatNumber(settings.length - setCount)
									})}
						</span>
						<Button variant="outline" size="sm" onclick={() => (view = 'all')}>
							{m.configuration_show_all()}
						</Button>
					</div>
				{/if}
			{:else}
				<h2 class="mb-2.5 text-sm font-semibold">{m.configuration_sections()}</h2>
				<div
					role="group"
					aria-label={m.configuration_sections()}
					class="flex flex-wrap gap-x-2 gap-y-3"
				>
					{#each sections as one (keyOf(one))}
						<Chip pressed={chosen.includes(keyOf(one))} onclick={() => toggle(one)}>
							<span class={cn(one.name !== null && 'font-mono')}>{sectionName(one.name)}</span>
							<span class="font-normal text-muted-foreground tabular-nums">
								{formatNumber(one.settings.length)}
							</span>
							{#if one.settings.some((setting) => setting.differs)}
								<AlertDot
									tone="yellow"
									label={m.configuration_differs_title()}
									class="inline-block"
								/>
							{/if}
						</Chip>
					{/each}
				</div>
				{#if shown.length === 0}
					<EmptyNote class="mt-4">{m.configuration_none_found()}</EmptyNote>
				{/if}
				{#each shown as one (keyOf(one))}
					<div class="mt-4">{@render sectionRows(one)}</div>
				{/each}
			{/if}
		</Card.Root>

		<p class="text-meta text-muted-foreground">
			{m.configuration_read_only()}
			<a
				href={CONFIGURATION_REFERENCE}
				target="_blank"
				rel="noopener noreferrer"
				class="text-brand underline-offset-2 hover:underline"
			>
				{m.configuration_reference()}
			</a>
		</p>
	{/if}
</section>
