<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-exclamation-point';
	import Plus from '@lucide/svelte/icons/plus';
	import type { Snippet } from 'svelte';
	import { disputed, type Candidate } from '#lib/candidates.ts';
	import CandidateSources from '#lib/components/document/CandidateSources.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { Button } from '#lib/components/ui/button/index.ts';

	// The values the signals proposed for an open field, best first, with what each signal
	// said; one that exists can be taken with a click. One that does not exist yet (a name the
	// language model read) is "neu"; with `oncreate` (admins) it is the offer "„…“ anlegen …",
	// which makes it in its dialog, the name filled in. A value a signal names and another signal
	// named another one against is marked (`disputed`). `lead` goes before a value's name (a
	// contact's logo, a type's icon).
	let {
		candidates,
		onpick,
		oncreate,
		lead
	}: {
		candidates: readonly Candidate[];
		onpick?: (value: unknown) => void;
		/** Makes a value that does not exist yet, by its name. */
		oncreate?: (name: string) => void;
		lead?: Snippet<[Candidate]>;
	} = $props();
</script>

<div class="flex flex-col gap-1.5">
	<p class="text-xs font-medium text-muted-foreground">{m.candidates_title()}</p>
	<ul class="flex flex-col gap-1.5">
		{#each candidates as candidate, index (index)}
			<li
				class="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg bg-card/70 px-2.5 py-1.5 text-sm"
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
						class="min-w-0 shrink text-left whitespace-normal"
						onclick={() => oncreate(candidate.label)}
					>
						<Plus aria-hidden="true" />
						{m.create_named({ name: candidate.label })}
					</Button>
				{:else}
					<span class="font-medium">{candidate.label}</span>
					{#if candidate.value === null}
						<span class="text-xs text-muted-foreground">{m.candidate_new()}</span>
					{/if}
				{/if}
				{#if disputed(candidate)}
					<span class="inline-flex items-center gap-1 text-xs text-lane-red-foreground">
						<CircleAlert class="size-3.5" aria-hidden="true" />
						{m.candidate_contradicted()}
					</span>
				{/if}
				<CandidateSources {candidate} />
			</li>
		{/each}
	</ul>
</div>
