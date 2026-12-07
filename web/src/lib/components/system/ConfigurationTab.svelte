<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import DetailList, { type DetailRow } from '#lib/components/DetailList.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import {
		bySection,
		inView,
		matches,
		variableOf,
		type ConfigSetting,
		type ConfigValue,
		type Configuration,
		type ConfigurationView
	} from '#lib/configuration.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The tab "Konfiguration" of the page "System", for admins (web/DESIGN.md, "System page"):
	// every setting as the API reads it and where it came from, beside the worker's as it kept it
	// at its start; secrets only as set or not, and their file. Read only: the settings come from
	// the environment and the configuration file.
	let configuration = $state<Configuration | null>(null);
	let problem = $state<string | null>(null);
	let view = $state<ConfigurationView>('all');
	let query = $state('');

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
	const differing = $derived(settings.filter((setting) => setting.differs).length);
	const shown = $derived(
		bySection(settings.filter((setting) => inView(setting, view) && matches(setting, query)))
	);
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

	function serviceLine(service: Configuration['api']): string {
		return m.configuration_service_line({ host: service.host, version: service.version });
	}

	const facts = $derived.by((): DetailRow[] => {
		if (!configuration) return [];
		const { api: own, worker } = configuration;
		return [
			[m.configuration_file(), own.config_file ?? m.configuration_file_none()],
			[m.configuration_col_api(), serviceLine(own)],
			[
				m.configuration_col_worker(),
				worker
					? m.configuration_worker_recorded({
							service: serviceLine(worker),
							moment: formatMoment(worker.recorded_at ?? '')
						})
					: m.configuration_worker_none()
			]
		];
	});
</script>

{#snippet valueOf(setting: ConfigSetting, value: ConfigValue)}
	<span class="flex flex-col items-start gap-1">
		{#if setting.secret}
			<span>{value.is_set ? m.configuration_secret_set() : m.configuration_unset()}</span>
			{#if value.secret_file}
				<span class="font-mono break-all text-muted-foreground">
					{m.configuration_secret_file({ path: value.secret_file })}
				</span>
			{/if}
		{:else if value.value === null}
			<span class="text-muted-foreground">{m.configuration_unset()}</span>
		{:else}
			<span class="font-mono break-all">{value.value}</span>
		{/if}
		<Badge variant={value.source === 'default' ? 'muted' : 'note'}>{SOURCES[value.source]()}</Badge>
	</span>
{/snippet}

<section class="flex flex-col gap-4" aria-labelledby="configuration-title">
	<SectionTitle
		size="card"
		id="configuration-title"
		tip={{ name: m.system_tab_configuration(), text: m.configuration_info() }}
	>
		{m.system_tab_configuration()}
	</SectionTitle>

	{#if problem}
		<LoadProblem {problem} onretry={load} />
	{:else if !configuration}
		<Loading />
	{:else}
		<Card.Root size="lg">
			<DetailList rows={facts} class="sm:grid-cols-[10rem_minmax(0,1fr)]" />
		</Card.Root>

		{#if differing > 0}
			<Alert.Root variant="warning" role="status">
				<Alert.Description>
					{differing === 1
						? m.configuration_differs_note_one()
						: m.configuration_differs_note({ count: formatNumber(differing) })}
				</Alert.Description>
			</Alert.Root>
		{/if}

		<div class="flex flex-wrap items-center justify-between gap-3">
			<Segmented
				label={m.configuration_view()}
				value={view}
				onchange={(value) => (view = value as ConfigurationView)}
				options={[
					{
						value: 'all',
						label: m.configuration_view_all(),
						count: formatNumber(settings.length)
					},
					{
						value: 'set',
						label: m.configuration_view_set(),
						count: formatNumber(settings.filter((setting) => inView(setting, 'set')).length)
					},
					{
						value: 'differs',
						label: m.configuration_view_differs(),
						count: formatNumber(differing)
					}
				]}
			/>
			<SearchField bind:value={query} label={m.configuration_search()} class="w-full sm:w-72" />
		</div>

		<Card.Root size="lg">
			{#if shown.length === 0}
				<EmptyNote>{m.configuration_none_found()}</EmptyNote>
			{:else}
				<Table.Root label={m.system_tab_configuration()} class="min-w-[720px] text-meta">
					<Table.Header>
						<Table.Row class="text-xs text-muted-foreground">
							<Table.Head class="pl-0">{m.configuration_col_name()}</Table.Head>
							<Table.Head>{m.configuration_col_api()}</Table.Head>
							{#if configuration.worker}
								<Table.Head>{m.configuration_col_worker()}</Table.Head>
							{/if}
							<Table.Head class="pr-0">{m.configuration_col_default()}</Table.Head>
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each shown as section (section.name)}
							<Table.Row class="hover:bg-transparent">
								<Table.Cell
									colspan={configuration.worker ? 4 : 3}
									class="pt-4 pl-0 font-mono text-xs font-medium text-muted-foreground"
								>
									{section.name ?? m.configuration_no_section()}
								</Table.Cell>
							</Table.Row>
							{#each section.settings as setting (setting.name)}
								<Table.Row>
									<Table.Cell class="pl-0 align-top">
										<span class="flex flex-col gap-0.5">
											<span class="font-mono font-medium break-all">{setting.name}</span>
											<span class="font-mono text-xs break-all text-muted-foreground">
												{variableOf(setting.name)}
											</span>
											<span class="text-xs text-muted-foreground">{ROLES[setting.role]()}</span>
										</span>
									</Table.Cell>
									<Table.Cell class="align-top">
										{@render valueOf(setting, setting.api)}
									</Table.Cell>
									{#if configuration.worker}
										<Table.Cell class="align-top">
											{#if setting.differs}
												<span class="flex flex-col items-start gap-1">
													<Badge variant="yellow">{m.configuration_differs()}</Badge>
													{#if setting.worker}
														{@render valueOf(setting, setting.worker)}
													{:else}
														<span class="text-muted-foreground">
															{m.configuration_worker_unknown()}
														</span>
													{/if}
												</span>
											{:else}
												<span class="text-muted-foreground">{m.configuration_same()}</span>
											{/if}
										</Table.Cell>
									{/if}
									<Table.Cell class="pr-0 align-top font-mono break-all text-muted-foreground">
										{setting.default ?? '–'}
									</Table.Cell>
								</Table.Row>
							{/each}
						{/each}
					</Table.Body>
				</Table.Root>
			{/if}
		</Card.Root>
		<p class="text-meta text-muted-foreground">{m.configuration_read_only()}</p>
	{/if}
</section>
