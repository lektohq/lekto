<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import CircleAlert from '@lucide/svelte/icons/circle-exclamation-point';
	import Plus from '@lucide/svelte/icons/plus';
	import Send from '@lucide/svelte/icons/send';
	import type { Snippet } from 'svelte';
	import { disputed, type Candidate } from '#lib/candidates.ts';
	import CandidateSources from '#lib/components/document/CandidateSources.svelte';
	import ProposalState from '#lib/components/document/ProposalState.svelte';
	import type { UserName } from '#lib/masterdata.svelte.ts';
	import type { Proposal } from '#lib/proposals.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { TONE_TEXT } from '#lib/tones.ts';
	import { cn } from '#lib/utils.ts';

	// The values the signals proposed for an open field, best first, with what each signal
	// said; one that exists can be taken with a click. One that does not exist yet (a name the
	// language model read) is, with `oncreate` (who may create its kind), the offer "„…“
	// anlegen …", which makes it in its dialog, the name filled in; with `onpropose` (who may
	// not) the offer "„…“ vorschlagen …"; proposed for this document, where its proposal stands
	// (`ProposalState`); else "neu". A value made from a proposal of this document says so
	// (`madeBy`). A value a signal names and another signal named another one against is marked
	// (`disputed`). `lead` goes before a value's name (a contact's logo, a type's icon). The one
	// the field holds has the chosen look and says so.
	let {
		candidates,
		current,
		onpick,
		oncreate,
		onpropose,
		proposalOf,
		madeBy,
		document = '',
		users = [],
		lead
	}: {
		candidates: readonly Candidate[];
		/** What the field holds now: its candidate is marked. */
		current?: unknown;
		onpick?: (value: unknown) => void;
		/** Makes a value that does not exist yet, by its name. */
		oncreate?: (name: string) => void;
		/** Proposes a value that does not exist yet, by its name, to who may create it. */
		onpropose?: (name: string) => void;
		/** The open or rejected proposal of a candidate that does not exist yet, if any. */
		proposalOf?: (candidate: Candidate) => Proposal | undefined;
		/** Who made a candidate from a proposal of this document ("Angelegt von … aus Deinem
		 * Vorschlag"), if one was. */
		madeBy?: (candidate: Candidate) => string | null;
		/** The document, whose proposals these are. */
		document?: string;
		users?: readonly UserName[];
		lead?: Snippet<[Candidate]>;
	} = $props();
</script>

<div class="flex flex-col gap-1.5">
	<p class="text-xs font-medium text-muted-foreground">{m.candidates_title()}</p>
	<ul class="flex flex-col gap-1.5">
		{#each candidates as candidate, index (index)}
			{const held = $derived(candidate.value !== null && candidate.value === current)}
			{const proposal = $derived(candidate.value === null ? proposalOf?.(candidate) : undefined)}
			{const made = $derived(candidate.value === null ? null : (madeBy?.(candidate) ?? null))}
			<li
				class={cn(
					'flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border px-2.5 py-1.5 text-sm',
					held ? 'border-primary bg-panel' : 'border-transparent bg-card/70'
				)}
			>
				{@render lead?.(candidate)}
				{#if candidate.value !== null && onpick}
					<Button
						variant="link"
						size="inline"
						onclick={() => onpick(candidate.value)}
						aria-label={m.candidate_pick({ name: candidate.label })}
					>
						{candidate.label}
					</Button>
				{:else if candidate.value === null && oncreate}
					<Button
						variant="link"
						size="inline"
						class="shrink text-left whitespace-normal"
						onclick={() => oncreate(candidate.label)}
					>
						<Plus aria-hidden="true" />
						{m.create_named({ name: candidate.label })}
					</Button>
				{:else if proposal}
					<ProposalState {proposal} {document} {users} />
				{:else if candidate.value === null && onpropose}
					<Button
						variant="link"
						size="inline"
						class="shrink text-left whitespace-normal"
						onclick={() => onpropose(candidate.label)}
					>
						<Send aria-hidden="true" />
						{m.propose_named({ name: candidate.label })}
					</Button>
				{:else}
					<span class="font-medium">{candidate.label}</span>
					{#if candidate.value === null}
						<span class="text-xs text-muted-foreground">{m.candidate_new()}</span>
					{/if}
				{/if}
				{#if held}
					<span class="inline-flex items-center gap-1 text-xs font-medium text-brand">
						<Check class="size-3.5" aria-hidden="true" />
						{m.candidate_held()}
					</span>
				{/if}
				{#if disputed(candidate)}
					<span class="inline-flex items-center gap-1 text-xs {TONE_TEXT.red}">
						<CircleAlert class="size-3.5" aria-hidden="true" />
						{m.candidate_contradicted()}
					</span>
				{/if}
				{#if made}
					<span class="basis-full text-xs text-muted-foreground">{made}</span>
				{/if}
				<CandidateSources {candidate} />
			</li>
		{/each}
	</ul>
</div>
