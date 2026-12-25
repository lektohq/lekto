<script lang="ts">
	import type { components } from '#lib/api/schema.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { modelCallLabel } from '#lib/model-calls.ts';
	import { m } from '#lib/paraglide/messages.js';

	// What stands out about a webhook, beside its name in the list and below it on its page: that
	// its calls are not signed, and that it calls a model.
	let { webhook }: { webhook: Pick<components['schemas']['WebhookOut'], 'signed' | 'model_call'> } =
		$props();
</script>

{#if !webhook.signed}
	<Badge variant="yellow">{m.webhook_unsigned()}</Badge>
{/if}
{#if webhook.model_call}
	<Badge variant="note">{modelCallLabel(webhook.model_call.kind)}</Badge>
{/if}
