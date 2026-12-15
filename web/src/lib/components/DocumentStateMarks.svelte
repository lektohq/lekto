<script lang="ts">
	import AlarmClock from '@lucide/svelte/icons/alarm-clock';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import type { components } from '#lib/api/schema.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { formatDate } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { isDue, isExpired } from '#lib/resubmission.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';

	type Document = Pick<
		components['schemas']['DocumentDetails'],
		'resubmission' | 'retention' | 'hidden'
	>;

	// The states of a document in a list (docs/use/documents.md, "Resubmission and retention"):
	// the clock with the day of its resubmission (only its editors get one), yellow and "fällig"
	// for a screen reader once due;
	// "abgelaufen" once it is kept until today or before (the server's day); "ausgeblendet".
	let { document, class: className = '' }: { document: Document; class?: string } = $props();

	const today = $derived(serverDay.today());
	const resubmission = $derived(document.resubmission ?? null);
	const expired = $derived(isExpired(document.retention, today));
	const hidden = $derived(Boolean(document.hidden));
</script>

{#if resubmission || expired || hidden}
	<span class="flex flex-wrap items-center gap-1.5 {className}">
		{#if resubmission}
			{@const due = isDue(resubmission, today)}
			<Badge variant={due ? 'yellow' : 'muted'} size="sm">
				<AlarmClock aria-hidden="true" />
				<!-- "fällig" in words, not only by the yellow. -->
				<span class="sr-only">
					{(due ? m.resubmission_on_due : m.resubmission_on)({
						day: formatDate(resubmission.day)
					})}
				</span>
				<span aria-hidden="true">
					{formatDate(resubmission.day, { day: '2-digit', month: '2-digit' })}
				</span>
			</Badge>
		{/if}
		{#if expired}
			<Badge variant="red" size="sm">{m.state_expired()}</Badge>
		{/if}
		{#if hidden}
			<Badge variant="muted" size="sm">
				<EyeOff aria-hidden="true" />
				{m.state_hidden()}
			</Badge>
		{/if}
	</span>
{/if}
