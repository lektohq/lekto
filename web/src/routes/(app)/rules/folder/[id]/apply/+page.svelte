<script lang="ts">
	import { page } from '$app/state';
	import ChannelRuleApply from '#lib/components/rules/ChannelRuleApply.svelte';
	import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
</script>

<ChannelRuleApply channel={FOLDER_RULES} id={page.params.id ?? ''} />
