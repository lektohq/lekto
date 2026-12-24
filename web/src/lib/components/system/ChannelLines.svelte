<script lang="ts">
	import type { Reason } from '#lib/reasons.ts';
	import { reasonText } from '#lib/reasons.ts';
	import { TONE_TEXT } from '#lib/tones.ts';

	// What an intake channel says under its name, in its row of the intake channels and in the
	// head of its page alike, for a mailbox and a folder: its settings and the last run in one
	// line, why a run failed (`destructive`), and what wants a look (`TONE_TEXT.yellow`:
	// a mail left out, a step the server refused, a file that could not be taken or moved).
	let {
		summary,
		error,
		cautions
	}: {
		summary: string;
		error: Reason | null | undefined;
		cautions: { key: string; text: string }[];
	} = $props();
</script>

<span class="text-sm text-muted-foreground">{summary}</span>
{#if error}
	<span class="text-sm text-destructive">{reasonText(error)}</span>
{/if}
{#each cautions as caution (caution.key)}
	<span class="text-sm {TONE_TEXT.yellow}">{caution.text}</span>
{/each}
