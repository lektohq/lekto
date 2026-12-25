<script lang="ts">
	import FileUp from '@lucide/svelte/icons/file-up';
	import { Button } from '#lib/components/ui/button/index.ts';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// A preset pasted as YAML, or a file of one chosen or dragged onto the field: its text
	// stands in the field, where it can be changed before the preview. What gives no text (a
	// folder dragged here) leaves the field as it is and is named below it.
	let { yaml = $bindable('') }: { yaml?: string } = $props();

	const uid = $props.id();
	let picker = $state<HTMLInputElement | null>(null);
	let over = $state(false);
	// The name of the file that could not be read, until other text comes in.
	let unread = $state<string | null>(null);

	async function take(file: File | undefined) {
		if (!file) return;
		try {
			yaml = await file.text();
			unread = null;
		} catch {
			unread = file.name;
		}
	}
</script>

<Field.Field>
	<HintLabel for="{uid}-yaml" label={m.preset_yaml()} hint={m.preset_yaml_info()} />
	<div
		role="presentation"
		class={['rounded-xl', over && 'ring-2 ring-ring']}
		ondragover={(event) => {
			event.preventDefault();
			over = true;
		}}
		ondragleave={() => (over = false)}
		ondrop={(event) => {
			event.preventDefault();
			over = false;
			void take(event.dataTransfer?.files[0]);
		}}
	>
		<Textarea
			id="{uid}-yaml"
			bind:value={yaml}
			rows={14}
			spellcheck={false}
			autocomplete="off"
			class="font-mono text-meta"
			placeholder={m.preset_yaml_placeholder()}
			aria-describedby="{uid}-hint"
			oninput={() => (unread = null)}
		/>
	</div>
	<div class="flex flex-wrap items-center gap-2">
		<Button type="button" variant="outline" size="sm" onclick={() => picker?.click()}>
			<FileUp aria-hidden="true" />
			{m.preset_file_choose()}
		</Button>
		<span class="text-meta text-muted-foreground max-sm:hidden">{m.preset_file_drop()}</span>
		<input
			bind:this={picker}
			type="file"
			accept=".yaml,.yml,application/yaml,text/yaml"
			class="sr-only"
			tabindex={-1}
			aria-hidden="true"
			onchange={(event) => {
				void take(event.currentTarget.files?.[0]);
				event.currentTarget.value = '';
			}}
		/>
	</div>
	{#if unread !== null}
		<Field.Error>{m.preset_file_unreadable({ name: unread })}</Field.Error>
	{/if}
	<Field.Description id="{uid}-hint">{m.preset_yaml_hint()}</Field.Description>
</Field.Field>
