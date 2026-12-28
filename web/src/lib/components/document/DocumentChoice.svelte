<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import { untrack } from 'svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { newestDocuments, searchTyped } from '#lib/document-search.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { mergeBlock, type Candidate } from '#lib/merge.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';

	// "Dokument aus Lekto wählen" (web/DESIGN.md, "Page stack"): a document whose pages join the
	// stack of "PDF bearbeiten", which merges the documents when applied. At first the newest
	// the user may read; typing searches the words of all of them. A document that cannot join
	// stands there disabled with why (on the stack already, a mail, being processed, not the
	// user's to edit, without page images).
	let {
		open = $bindable(false),
		there,
		onpick
	}: {
		open?: boolean;
		/** The documents on the stack already. */
		there: readonly string[];
		onpick: (document: Candidate) => void;
	} = $props();

	let query = $state('');
	/** The newest documents; null until they are read. */
	let recent = $state<Candidate[] | null>(null);
	let problem = $state<string | null>(null);
	let found = $state<Candidate[] | null>(null);
	let picked = $state<string | null>(null);

	const begin = latest();
	let shown = false;
	$effect(() => {
		if (open && !shown) untrack(start);
		shown = open;
	});

	function start() {
		query = '';
		found = null;
		picked = null;
		load();
	}

	function load() {
		const current = begin();
		void newestDocuments().then(
			(documents) => {
				if (!current()) return;
				recent = documents;
				problem = null;
			},
			(error) => {
				if (current()) problem = describeError(error);
			}
		);
	}

	$effect(() =>
		searchTyped(query, {
			recent: () => untrack(() => recent),
			read: (document) => document,
			show: (documents) => (found = documents)
		})
	);

	const listed = $derived(found ?? recent);
	const rows = $derived(
		(listed ?? []).map((document) => ({
			document,
			reason: mergeBlock(document, session.user, there)
		}))
	);

	const pages = (count: number | null) =>
		count === 1 ? m.page_edit_pages_one() : m.page_edit_pages({ count: formatNumber(count ?? 0) });

	// The choice counts only while its row stands there: a search may have taken it away.
	const choice = $derived(
		rows.find((item) => item.document.id === picked && item.reason === null) ?? null
	);

	async function add() {
		if (!choice) return;
		onpick(choice.document);
		open = false;
	}
</script>

<FormDialog
	bind:open
	title={m.pick_document_title()}
	description={m.pick_document_description()}
	submitLabel={m.pick_document_add()}
	shortSubmitLabel={m.page_edit_add()}
	disabled={choice === null}
	size="md"
	action={add}
>
	<SearchField bind:value={query} label={m.pick_document_search()} />
	<PanelState
		problem={found ? null : problem}
		loading={listed === null}
		empty={rows.length === 0 ? m.pick_document_empty() : null}
		size="sm"
		onretry={load}
	>
		<div role="radiogroup" aria-label={m.pick_document_title()} class="flex flex-col">
			{#each rows as { document, reason } (document.id)}
				<Choice
					type="radio"
					name="pick-document"
					value={document.id}
					bind:group={picked}
					disabled={reason !== null}
					class="w-full max-w-full border-b py-2.5 last:border-b-0"
				>
					<span class="flex min-w-0 flex-col">
						<span class="truncate font-medium">{document.title}</span>
						<span class="truncate text-meta text-muted-foreground">
							{formatDate(document.created_at)} · {pages(document.page_count)}{reason
								? ` · ${reason}`
								: ''}
						</span>
					</span>
				</Choice>
			{/each}
		</div>
	</PanelState>
</FormDialog>
