<!-- A stand-in for a part a test replaces (`vi.mock`): it only marks where it stands, by a name. -->
<script lang="ts">
	let { name = '' }: { name?: string } = $props();
</script>

<div data-stub={name}></div>
