<script lang="ts">
	import { page } from '$app/state';
	import ChannelRulePage from '#lib/components/rules/ChannelRulePage.svelte';
	import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
</script>

{#key page.params.id}
	<ChannelRulePage channel={FOLDER_RULES} id={page.params.id ?? null} />
{/key}
