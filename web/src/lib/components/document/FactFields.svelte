<script lang="ts">
	import { Input } from '#lib/components/ui/input/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The value of a fact as the document writes it: the field a person adds a fact with
	// (`FactAdd`) and corrects one with (`FactDecide`).
	let { value = $bindable() }: { value: string } = $props();
</script>

<label class="flex flex-col gap-1 text-sm">
	<span class="text-xs text-muted-foreground">{m.facts_decide_value()}</span>
	<Input class="font-mono" bind:value autocomplete="off" spellcheck="false" />
</label>
