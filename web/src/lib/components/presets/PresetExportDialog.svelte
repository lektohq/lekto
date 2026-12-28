<script lang="ts">
	import { toast } from 'svelte-sonner';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import { describeError, NotCopied } from '#lib/errors.ts';
	import { fileSize } from '#lib/file-passport.ts';
	import { formatList } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import {
		download,
		type Exported,
		exportPreset,
		fileName,
		KIND_NAMES,
		keyOf,
		namedThing,
		type PresetNeed,
		preview
	} from '#lib/presets.ts';

	// A thing here as a preset (web/DESIGN.md, "Presets"): the YAML of its saved state with what it
	// needs (a type's groups and, ticked, its fields), what came along, and the names that stand
	// as placeholders; never an id, a URL or a secret. Downloaded as a file or copied.
	let {
		open = $bindable(false),
		thing
	}: {
		open?: boolean;
		/** What is exported, with the name it has here. */
		thing: { kind: Exported['kind']; id: string; name: string };
	} = $props();

	let fields = $state(true);
	// The file as it is ticked: none while it loads, or where that failed.
	let yaml = $state<string | null>(null);
	let problem = $state<string | null>(null);
	let along = $state<PresetNeed[]>([]);
	let placeholders = $state<PresetNeed[]>([]);
	const begin = latest();

	// Read once: the page behind may read its thing anew meanwhile.
	const kind = $derived(thing.kind);
	const id = $derived(thing.id);
	const what = $derived<Exported>(kind === 'document_type' ? { kind, id, fields } : { kind, id });
	$effect(() => {
		if (open) void load(what);
	});

	async function load(what: Exported) {
		const mine = begin();
		yaml = null;
		problem = null;
		try {
			const text = await exportPreset(what);
			// What it holds and names, as an import reads it.
			const read = await preview({ yaml: text }, []);
			if (!mine()) return;
			yaml = text;
			// What comes along: all but the thing itself.
			const itself = keyOf(thing.kind, thing.name);
			along = read.things.filter(
				(each) => each.in_preset && keyOf(each.kind, each.name) !== itself
			);
			placeholders = read.references.filter((each) => each.placeholder);
		} catch (error) {
			if (mine()) problem = describeError(error);
		}
	}

	const name = $derived(fileName(thing.name));
	const size = $derived(yaml === null ? '' : fileSize(new Blob([yaml]).size));
</script>

<FormDialog
	bind:open
	title={m.preset_export_title({ name: thing.name })}
	description={m.preset_export_hint()}
	submitLabel={m.preset_download()}
	size="lg"
	guarded={false}
	disabled={yaml === null}
	action={async () => {
		if (yaml !== null) download(name, yaml);
	}}
	alternative={{
		label: m.preset_copy(),
		disabled: yaml === null,
		action: async () => {
			if (yaml === null) return;
			if (!(await writeClipboard(yaml))) throw new NotCopied();
			toast.success(m.preset_copied());
		}
	}}
>
	{#if thing.kind === 'document_type'}
		<Choice bind:checked={fields}>{m.preset_export_fields()}</Choice>
	{/if}
	{#if problem}
		<LoadProblem {problem} onretry={() => load(what)} />
	{:else if yaml === null}
		<Loading />
	{:else}
		{#if along.length > 0}
			<div class="flex flex-col gap-1.5">
				<span class="text-meta text-muted-foreground">{m.preset_export_along()}</span>
				<div class="flex flex-wrap gap-1.5">
					{#each along as each (`${each.kind}:${each.name}`)}
						<Badge variant="note">{KIND_NAMES[each.kind]()} {each.name}</Badge>
					{/each}
				</div>
			</div>
		{/if}
		<!-- It scrolls: a region the keyboard reaches, named by its file. -->
		<CodeBlock label={name} class="max-h-80 shrink-0">{yaml}</CodeBlock>
		<p class="text-meta text-muted-foreground">
			<span class="font-mono">{name}</span> · {size}
		</p>
		{#if placeholders.length > 0}
			<p class="text-sm">
				{m.preset_export_placeholders({ names: formatList(placeholders.map(namedThing)) })}
			</p>
		{/if}
		<p class="text-sm text-muted-foreground">{m.preset_export_never()}</p>
		<p class="text-sm text-muted-foreground">{m.preset_export_read()}</p>
	{/if}
</FormDialog>
